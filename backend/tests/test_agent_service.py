"""
Unit tests for InventoryAgentService.
Tests prompt preparation, response parsing, and error handling with MockGeminiClient.
"""

import json
import unittest
from unittest.mock import patch
from app.models.inventory import ProductCreate
from app.services.agent import (
    GeminiServiceError,
    GeminiUnavailableError,
    InventoryAgentService,
)
from app.services.inventory_analysis import InventoryAnalysisService
from tests.fake_inventory_repo import InMemoryInventoryRepository
from tests.mock_gemini_client import MockGeminiClient


class TestInventoryAgentService(unittest.TestCase):
    """Test suite for AI Agent service logic and safety boundaries."""

    def setUp(self):
        self.repo = InMemoryInventoryRepository()
        self.analysis_service = InventoryAnalysisService(inventory_service=self.repo)

        # Seed sample inventory
        self.repo.create_product(
            ProductCreate(
                name="Coffee Beans",
                sku="COF-01",
                category="Beverages",
                quantity=0,
                reorder_point=10,
                unit_cost=15.0,
            )
        )
        self.repo.create_product(
            ProductCreate(
                name="Paper Napkins",
                sku="NAP-01",
                category="Supplies",
                quantity=45,
                reorder_point=10,
                unit_cost=1.5,
            )
        )

        self.mock_client = MockGeminiClient()
        self.agent_service = InventoryAgentService(
            analysis_service=self.analysis_service,
            gemini_client_provider=lambda: self.mock_client,
            base_delay=0.0,
        )

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_generate_inventory_insights_success(self, mock_is_configured):
        mock_insights = {
            "summary": "The inventory has 1 out-of-stock item and 1 overstocked item.",
            "critical_alerts": ["COF-01 (Coffee Beans) is completely out of stock."],
            "reorder_advice": "Reorder 20 units of Coffee Beans to restore target buffer.",
            "overstock_advice": "Consider promotional bundling for Paper Napkins to release working capital.",
            "action_items": [
                "Place order for 20 units of COF-01 immediately.",
                "Review supplier terms for paper goods.",
            ],
        }
        self.mock_client.set_response(json.dumps(mock_insights))

        insights = self.agent_service.generate_inventory_insights()
        self.assertEqual(insights.summary, mock_insights["summary"])
        self.assertEqual(len(insights.critical_alerts), 1)
        self.assertIn("COF-01", insights.critical_alerts[0])
        self.assertEqual(len(insights.action_items), 2)

        # Verify ground truth was sent in prompt
        last_prompt = self.mock_client.models.last_call["contents"]
        self.assertIn("COF-01", last_prompt)
        self.assertIn("Coffee Beans", last_prompt)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_answer_inventory_query_success(self, mock_is_configured):
        mock_answer = {
            "answer": "Coffee Beans (COF-01) is currently out of stock with 0 units on hand.",
            "relevant_skus": ["COF-01"],
            "referenced_metrics": {"current_quantity": 0, "reorder_point": 10},
            "suggested_followups": [
                "What is the total reorder cost for coffee?",
                "Which supplier provides COF-01?",
            ],
        }
        self.mock_client.set_response(json.dumps(mock_answer))

        response = self.agent_service.answer_inventory_query("Which items are out of stock?")
        self.assertEqual(response.answer, mock_answer["answer"])
        self.assertEqual(response.relevant_skus, ["COF-01"])
        self.assertEqual(response.referenced_metrics["current_quantity"], 0)
        self.assertEqual(len(response.suggested_followups), 2)

    @patch("app.core.gemini.is_gemini_configured", return_value=False)
    def test_unconfigured_gemini_raises_error(self, mock_is_configured):
        with self.assertRaises(GeminiUnavailableError):
            self.agent_service.generate_inventory_insights()

        with self.assertRaises(GeminiUnavailableError):
            self.agent_service.answer_inventory_query("Any stock issues?")

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_gemini_api_network_error_handling(self, mock_is_configured):
        self.mock_client.set_error(RuntimeError("Connection timeout to Gemini"))

        with self.assertRaises(GeminiServiceError) as ctx:
            self.agent_service.generate_inventory_insights()
        self.assertIn("Connection timeout", str(ctx.exception))

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_malformed_model_response_handling(self, mock_is_configured):
        self.mock_client.set_response("This is plain text, not valid JSON")

        with self.assertRaises(GeminiServiceError) as ctx:
            self.agent_service.generate_inventory_insights()
        self.assertIn("Failed to parse", str(ctx.exception))

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_gemini_transient_503_retries_and_succeeds(self, mock_is_configured):
        """Verify transient 503 error is retried and succeeds on attempt 2."""
        from google.genai.errors import ServerError
        mock_insights = {
            "summary": "Recovered briefing.",
            "critical_alerts": [],
            "reorder_advice": "No reorders needed.",
            "overstock_advice": None,
            "action_items": [],
        }
        self.mock_client.set_side_effects([
            ServerError(503, {"error": {"message": "The model is overloaded."}}),
            json.dumps(mock_insights),
        ])

        insights = self.agent_service.generate_inventory_insights()
        self.assertEqual(insights.summary, "Recovered briefing.")
        self.assertEqual(self.mock_client.models.call_count, 2)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_gemini_transient_429_retries_and_succeeds(self, mock_is_configured):
        """Verify transient 429 quota burst error is retried and succeeds on attempt 2."""
        from google.genai.errors import ClientError
        mock_answer = {
            "answer": "Recovered query answer.",
            "relevant_skus": [],
            "referenced_metrics": {},
            "suggested_followups": [],
        }
        self.mock_client.set_side_effects([
            ClientError(429, {"error": {"message": "Resource exhausted / Rate limit."}}),
            json.dumps(mock_answer),
        ])

        response = self.agent_service.answer_inventory_query("Stock status?")
        self.assertEqual(response.answer, "Recovered query answer.")
        self.assertEqual(self.mock_client.models.call_count, 2)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_gemini_non_transient_404_fails_fast_without_retry(self, mock_is_configured):
        """Verify non-transient 404 (deprecated or missing model) fails immediately without retry."""
        from google.genai.errors import ClientError
        self.mock_client.set_error(
            ClientError(404, {"error": {"message": "models/gemini-2.5-flash is no longer available"}})
        )

        with self.assertRaises(GeminiServiceError) as ctx:
            self.agent_service.generate_inventory_insights()
        self.assertIn("no longer available", str(ctx.exception))
        self.assertEqual(self.mock_client.models.call_count, 1)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_gemini_transient_exhausts_retries_and_raises(self, mock_is_configured):
        """Verify persistent transient failure exhausts max retries and raises GeminiServiceError."""
        from google.genai.errors import ServerError
        self.mock_client.set_error(
            ServerError(503, {"error": {"message": "Persistent 503 overload."}})
        )

        with self.assertRaises(GeminiServiceError) as ctx:
            self.agent_service.generate_inventory_insights()
        self.assertIn("Persistent 503 overload", str(ctx.exception))
        # 1 initial + 2 retries = 3 calls
        self.assertEqual(self.mock_client.models.call_count, 3)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_insights_normal_ai_sets_is_ai_generated_true(self, mock_is_configured):
        mock_insights = {
            "summary": "AI summary.",
            "critical_alerts": [],
            "reorder_advice": "Reorder COF-01.",
            "overstock_advice": None,
            "action_items": [],
        }
        self.mock_client.set_response(json.dumps(mock_insights))

        insights = self.agent_service.generate_inventory_insights(allow_fallback=True)
        self.assertTrue(insights.is_ai_generated)
        self.assertIsNone(insights.fallback_reason)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_insights_fallback_on_503_returns_deterministic_data(self, mock_is_configured):
        from google.genai.errors import ServerError
        self.mock_client.set_error(
            ServerError(503, {"error": {"message": "High demand 503."}})
        )

        insights = self.agent_service.generate_inventory_insights(allow_fallback=True)
        self.assertFalse(insights.is_ai_generated)
        self.assertIsNotNone(insights.fallback_reason)
        self.assertIn("Rule-based inventory summary", insights.summary)
        self.assertTrue(any("COF-01" in alert for alert in insights.critical_alerts))
        self.assertIn("NAP-01", insights.overstock_advice or "")

    @patch("app.core.gemini.is_gemini_configured", return_value=False)
    def test_insights_fallback_when_unconfigured(self, mock_is_configured):
        insights = self.agent_service.generate_inventory_insights(allow_fallback=True)
        self.assertFalse(insights.is_ai_generated)
        self.assertIn("not configured", (insights.fallback_reason or "").lower())
        self.assertIn("COF-01", insights.critical_alerts[0])

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_ask_ai_fallback_supported_inventory_question(self, mock_is_configured):
        from google.genai.errors import ServerError
        self.mock_client.set_error(
            ServerError(503, {"error": {"message": "High demand 503."}})
        )

        response = self.agent_service.answer_inventory_query(
            "Which items are out of stock?", allow_fallback=True
        )
        self.assertFalse(response.is_ai_generated)
        self.assertIsNotNone(response.fallback_reason)
        self.assertIn("COF-01", response.relevant_skus)
        self.assertIn("Coffee Beans", response.answer)
        self.assertEqual(response.referenced_metrics.get("out_of_stock_count"), 1)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_ask_ai_fallback_unsupported_question_states_limitation(self, mock_is_configured):
        from google.genai.errors import ServerError
        self.mock_client.set_error(
            ServerError(503, {"error": {"message": "High demand 503."}})
        )

        response = self.agent_service.answer_inventory_query(
            "What were our store sales last Tuesday?", allow_fallback=True
        )
        self.assertFalse(response.is_ai_generated)
        self.assertIn("cannot be answered", response.answer.lower())
        self.assertEqual(response.relevant_skus, [])

    @patch("app.core.gemini.is_gemini_configured", return_value=False)
    def test_ask_ai_fallback_low_stock_only_question(self, mock_is_configured):
        """Verify low-stock-only query reports low-stock/reorder items."""
        response = self.agent_service.answer_inventory_query(
            "Which items are low stock and need reordering?", allow_fallback=True
        )
        self.assertFalse(response.is_ai_generated)
        self.assertIn("COF-01", response.relevant_skus)
        self.assertIn("Coffee Beans", response.answer)
        self.assertNotIn("Out-of-stock items", response.answer)
        self.assertEqual(response.referenced_metrics.get("low_stock_count"), 1)

    @patch("app.core.gemini.is_gemini_configured", return_value=False)
    def test_ask_ai_fallback_combined_low_and_out_of_stock_with_low_only_catalog(self, mock_is_configured):
        """Verify combined query reports low-stock items even when 0 items are out of stock."""
        low_only_repo = InMemoryInventoryRepository()
        low_only_repo.create_product(
            ProductCreate(
                name="Organic Almond Milk 1L",
                sku="ALM-001",
                category="Dairy Alternatives",
                quantity=5,
                reorder_point=10,
                unit="pcs",
                unit_cost=4.5,
            )
        )
        svc = InventoryAgentService(
            analysis_service=InventoryAnalysisService(inventory_service=low_only_repo),
            gemini_client_provider=lambda: self.mock_client,
            base_delay=0.0,
        )
        response = svc.answer_inventory_query(
            "Which items are critically low or out of stock?", allow_fallback=True
        )
        self.assertFalse(response.is_ai_generated)
        self.assertIn("No products are currently out of stock", response.answer)
        self.assertIn("ALM-001", response.relevant_skus)
        self.assertIn("Organic Almond Milk 1L", response.answer)
        self.assertIn("5/10 pcs", response.answer)
        self.assertEqual(response.referenced_metrics.get("out_of_stock_count"), 0)
        self.assertEqual(response.referenced_metrics.get("low_stock_count"), 1)

    @patch("app.core.gemini.is_gemini_configured", return_value=False)
    def test_ask_ai_fallback_combined_with_both_out_of_stock_and_low_stock(self, mock_is_configured):
        """Verify combined query reports both out-of-stock and low-stock products without omission."""
        self.repo.create_product(
            ProductCreate(
                name="Organic Almond Milk 1L",
                sku="ALM-001",
                category="Dairy Alternatives",
                quantity=5,
                reorder_point=10,
                unit="pcs",
                unit_cost=4.5,
            )
        )
        response = self.agent_service.answer_inventory_query(
            "Which items are critically low or out of stock?", allow_fallback=True
        )
        self.assertFalse(response.is_ai_generated)
        self.assertIn("COF-01", response.relevant_skus)
        self.assertIn("ALM-001", response.relevant_skus)
        self.assertIn("Out-of-stock items (1): COF-01", response.answer)
        self.assertIn("1 low-stock item(s)", response.answer)
        self.assertIn("ALM-001", response.answer)
        self.assertEqual(response.referenced_metrics.get("out_of_stock_count"), 1)
        self.assertEqual(response.referenced_metrics.get("low_stock_count"), 2)

    @patch("app.core.gemini.is_gemini_configured", return_value=False)
    def test_ask_ai_fallback_combined_with_neither_category(self, mock_is_configured):
        """Verify combined query cleanly reports healthy catalog when neither category exists."""
        healthy_repo = InMemoryInventoryRepository()
        healthy_repo.create_product(
            ProductCreate(
                name="Whole Bean Espresso",
                sku="ESP-01",
                category="Beverages",
                quantity=25,
                reorder_point=10,
                unit="bags",
                unit_cost=12.0,
            )
        )
        svc = InventoryAgentService(
            analysis_service=InventoryAnalysisService(inventory_service=healthy_repo),
            gemini_client_provider=lambda: self.mock_client,
            base_delay=0.0,
        )
        response = svc.answer_inventory_query(
            "Which items are critically low or out of stock?", allow_fallback=True
        )
        self.assertFalse(response.is_ai_generated)
        self.assertEqual(response.relevant_skus, [])
        self.assertIn("No products are currently out of stock", response.answer)
        self.assertIn("No items are currently at or below their reorder point", response.answer)
        self.assertEqual(response.referenced_metrics.get("out_of_stock_count"), 0)
        self.assertEqual(response.referenced_metrics.get("low_stock_count"), 0)

    @patch("app.core.gemini.is_gemini_configured", return_value=False)
    def test_deterministic_fallback_uses_inr_currency_formatting(self, mock_is_configured):
        """Verify deterministic insights and Ask AI fallback format all costs in INR (₹)."""
        from app.services.agent import format_inr
        self.assertEqual(format_inr(67.5), "₹67.50")
        self.assertEqual(format_inr(123456.78), "₹1,23,456.78")

        insights = self.agent_service.generate_inventory_insights(allow_fallback=True)
        self.assertIn("₹", insights.reorder_advice)
        self.assertNotIn("$", insights.reorder_advice)

        query_resp = self.agent_service.answer_inventory_query(
            "What is our total recommended reorder cost?", allow_fallback=True
        )
        self.assertIn("₹", query_resp.answer)
        self.assertNotIn("$", query_resp.answer)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_invalid_credentials_401_fails_fast_and_activates_fallback(self, mock_is_configured):
        """Verify 401 invalid credentials fail fast (1 call) and activate fallback without leaking secrets."""
        from google.genai.errors import ClientError
        with patch("app.core.config.settings.GEMINI_API_KEY", "test-secret-key-xyz"):
            self.mock_client.set_error(
                ClientError(401, {"error": {"message": "API key test-secret-key-xyz is invalid."}})
            )
            with self.assertRaises(GeminiServiceError) as ctx:
                self.agent_service.generate_inventory_insights(allow_fallback=False)
            self.assertNotIn("test-secret-key-xyz", str(ctx.exception))
            self.assertIn("[REDACTED]", str(ctx.exception))
            self.assertEqual(self.mock_client.models.call_count, 1)

            # With fallback enabled, returns grounded rule-based briefing
            insights = self.agent_service.generate_inventory_insights(allow_fallback=True)
            self.assertFalse(insights.is_ai_generated)
            self.assertIn("COF-01", insights.critical_alerts[0])

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_gemini_timeout_retries_and_falls_back(self, mock_is_configured):
        """Verify httpx.ReadTimeout is retried (3 total calls) and falls back cleanly."""
        import httpx
        self.mock_client.set_error(httpx.ReadTimeout("Upstream read timed out"))

        insights = self.agent_service.generate_inventory_insights(allow_fallback=True)
        self.assertFalse(insights.is_ai_generated)
        self.assertEqual(self.mock_client.models.call_count, 3)
        self.assertIn("Rule-based inventory summary", insights.summary)

    @patch("app.core.gemini.is_gemini_configured", return_value=True)
    def test_markdown_fenced_json_parses_cleanly(self, mock_is_configured):
        """Verify JSON wrapped in markdown code fences parses cleanly into InventoryInsightsResponse."""
        fenced = "```json\n" + json.dumps({
            "summary": "Fenced summary.",
            "critical_alerts": [],
            "reorder_advice": "Reorder ₹300.00.",
            "overstock_advice": None,
            "action_items": ["Review COF-01"],
        }) + "\n```"
        self.mock_client.set_response(fenced)

        insights = self.agent_service.generate_inventory_insights()
        self.assertTrue(insights.is_ai_generated)
        self.assertEqual(insights.summary, "Fenced summary.")

    def test_gemini_client_configures_bounded_timeout(self):
        """Verify get_gemini_client sets bounded millisecond HttpOptions timeout."""
        from app.core import gemini as gemini_mod
        gemini_mod._gemini_client = None
        with patch("app.core.config.settings.GEMINI_API_KEY", "dummy-test-key-123"):
            with patch("app.core.gemini.genai.Client") as mock_ctor:
                gemini_mod.get_gemini_client()
                mock_ctor.assert_called_once()
                kwargs = mock_ctor.call_args.kwargs
                self.assertEqual(kwargs["http_options"].timeout, gemini_mod.DEFAULT_GEMINI_TIMEOUT_MS)
        gemini_mod._gemini_client = None


if __name__ == "__main__":
    unittest.main()
