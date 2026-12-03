"""
Gemini AI Agent Engine Service for ShopOps.
Consumes structured, deterministic inventory analysis and produces business insights
and natural language Q&A. Strictly read-only; cannot write to database or execute actions.
"""

import json
import logging
import time
from typing import Any, Callable, Dict, Optional
import httpx
from fastapi import Depends
from google.genai import types
from app.core import gemini
from app.core.config import settings
from app.models.agent import (
    AgentQueryResponse,
    InventoryInsightsResponse,
)
from app.models.analysis import (
    InventoryAnalysisSummary,
    StockStatus,
)
from app.services.inventory_analysis import (
    InventoryAnalysisService,
    get_inventory_analysis_service,
)

logger = logging.getLogger("shopops.agent")


class AgentServiceError(Exception):
    """Base exception for AI Agent operations."""
    pass


class GeminiUnavailableError(AgentServiceError):
    """Raised when the Gemini API key is missing or unconfigured."""
    pass


class GeminiServiceError(AgentServiceError):
    """Raised when an error occurs during Gemini generation or response parsing."""
    pass


def format_inr(amount: float) -> str:
    """Format a numeric amount in Indian Rupees (₹) using Indian number grouping."""
    negative = amount < 0
    val = abs(amount)
    whole, dec = f"{val:.2f}".split(".")
    if len(whole) > 3:
        last_three = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        grouped = ",".join(reversed(groups)) + "," + last_three
    else:
        grouped = whole
    sign = "-" if negative else ""
    return f"{sign}₹{grouped}.{dec}"


def _redact_secrets(message: str) -> str:
    """Ensure configured API keys are never echoed in logs or error messages."""
    api_key = (settings.GEMINI_API_KEY or "").strip()
    if api_key and api_key in message:
        return message.replace(api_key, "[REDACTED]")
    return message


def _parse_json_response(raw_text: Optional[str]) -> Dict[str, Any]:
    """Parse JSON from Gemini output, stripping optional markdown code fences."""
    text = (raw_text or "").strip()
    if not text:
        return {}
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def is_transient_gemini_error(exc: Exception) -> bool:
    """
    Determine if an exception represents a transient Gemini API failure suitable for retry.
    Matches HTTP 503 (service unavailable / high demand / model overloaded),
    HTTP 429 (quota burst / rate limit), HTTP 504 (gateway timeout), and network timeouts.
    Never matches non-transient client errors (400, 401, 403, 404).
    """
    code = getattr(exc, "code", None)
    if code in (429, 503, 504):
        return True

    response = getattr(exc, "response", None)
    if response is not None and getattr(response, "status_code", None) in (429, 503, 504):
        return True

    if isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, ConnectionError)):
        return True

    err_str = str(exc).lower()
    if any(k in err_str for k in ("503", "overloaded", "high demand", "429", "resource exhausted", "try again later", "timed out", "timeout")):
        if not any(k in err_str for k in ("404", "not found", "401", "unauthorized", "invalid api key", "403", "permission denied")):
            return True

    return False


class InventoryAgentService:
    """
    AI Operations Assistant powered by Google Gemini.
    Strict safety guarantees:
    - Zero write access to database or storage.
    - Grounded exclusively in deterministic inventory analysis results.
    - Cannot alter deterministic quantities or reorder points.
    - Gracefully handles missing keys and model failures.
    - Safe bounded retry for transient upstream 503/429 errors.
    """

    def __init__(
        self,
        analysis_service: InventoryAnalysisService,
        gemini_client_provider: Callable[[], Any] = gemini.get_gemini_client,
        max_retries: int = 2,
        base_delay: float = 1.0,
    ):
        self.analysis_service = analysis_service
        self.get_client = gemini_client_provider
        self.max_retries = max_retries
        self.base_delay = base_delay

    def _ensure_gemini_configured(self) -> None:
        if not gemini.is_gemini_configured():
            raise GeminiUnavailableError(
                "Gemini AI service is not configured. "
                "Please set GEMINI_API_KEY in backend/.env before invoking AI agent features."
            )

    def _call_gemini_with_retry(
        self,
        client: Any,
        model: str,
        contents: str,
        config: Any,
        action_name: str = "request",
    ) -> Any:
        """
        Execute client.models.generate_content with bounded exponential backoff
        for transient upstream errors (503 High Demand / Model Overloaded, 429 Rate Limit).
        Fails fast on non-transient errors (404 deprecated model, 401 invalid key).
        """
        last_exception: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                return client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                last_exception = exc
                if attempt < self.max_retries and is_transient_gemini_error(exc):
                    delay = self.base_delay * (2 ** attempt)
                    logger.warning(
                        "Gemini API transient failure on attempt %d/%d (%s). Retrying in %.2fs...",
                        attempt + 1,
                        self.max_retries + 1,
                        _redact_secrets(str(exc)),
                        delay,
                    )
                    if delay > 0:
                        time.sleep(delay)
                else:
                    break

        safe_error = _redact_secrets(str(last_exception))
        raise GeminiServiceError(f"Gemini API {action_name} failed: {safe_error}") from last_exception

    def _build_deterministic_insights_fallback(
        self,
        analysis: InventoryAnalysisSummary,
        reason: str,
    ) -> InventoryInsightsResponse:
        """
        Construct a purely rule-based executive briefing from deterministic inventory analysis
        when Gemini AI is unavailable. Never fabricates data or labels output as AI-generated.
        """
        out_of_stock = [i for i in analysis.items if i.status == StockStatus.OUT_OF_STOCK]
        low_only = [i for i in analysis.items if i.status == StockStatus.LOW_STOCK]
        overstock = [i for i in analysis.items if i.status == StockStatus.OVERSTOCK]
        reorder_items = [i for i in analysis.items if i.recommended_reorder_quantity > 0]

        summary = (
            f"Rule-based inventory summary: {analysis.total_products} product(s) "
            f"({analysis.total_inventory_units} total units on hand). "
            f"{analysis.out_of_stock_count} out of stock, "
            f"{len(low_only)} low stock, "
            f"{analysis.normal_stock_count} normal, and "
            f"{analysis.overstock_count} overstocked."
        )

        critical_alerts = [
            f"{item.sku} ({item.name}): OUT OF STOCK (0 {item.unit}; reorder {item.recommended_reorder_quantity} {item.unit})."
            for item in out_of_stock
        ] + [
            f"{item.sku} ({item.name}): LOW STOCK ({item.current_quantity}/{item.reorder_point} {item.unit}; reorder {item.recommended_reorder_quantity} {item.unit})."
            for item in low_only
        ]

        if reorder_items:
            reorder_advice = (
                f"Deterministic rules recommend reordering {analysis.total_recommended_reorder_units} total unit(s) "
                f"across {len(reorder_items)} SKU(s), with an estimated total reorder cost of "
                f"{format_inr(analysis.estimated_total_reorder_cost)}."
            )
        else:
            reorder_advice = "No replenishment is currently required; all products are above their reorder thresholds."

        overstock_advice = None
        if overstock:
            overstock_skus = ", ".join(f"{i.sku} ({i.name}: {i.current_quantity} {i.unit})" for i in overstock[:5])
            overstock_advice = (
                f"{len(overstock)} SKU(s) exceed 3x reorder threshold: {overstock_skus}. "
                f"Review stock levels to avoid tying up working capital."
            )

        action_items = [
            f"Create approval request for {item.sku} ({item.name}) to reorder {item.recommended_reorder_quantity} {item.unit}."
            for item in (out_of_stock + low_only)[:5]
        ]
        if not action_items:
            action_items.append("Continue monitoring stock levels; no immediate reorder approvals needed.")

        return InventoryInsightsResponse(
            summary=summary,
            critical_alerts=critical_alerts,
            reorder_advice=reorder_advice,
            overstock_advice=overstock_advice,
            action_items=action_items,
            is_ai_generated=False,
            fallback_reason=reason,
        )

    def _build_deterministic_query_fallback(
        self,
        query: str,
        analysis: InventoryAnalysisSummary,
        reason: str,
    ) -> AgentQueryResponse:
        """
        Answer supported inventory questions strictly from deterministic analysis data
        when Gemini AI is unavailable. Explicitly states when a question cannot be answered
        from available catalog data.
        """
        q_lower = query.strip().lower()

        matched_items = [
            item
            for item in analysis.items
            if item.sku.lower() in q_lower
            or item.name.lower() in q_lower
            or item.category.lower() in q_lower
        ]

        out_of_stock = [i for i in analysis.items if i.status == StockStatus.OUT_OF_STOCK]
        low_only = [i for i in analysis.items if i.status == StockStatus.LOW_STOCK]
        low_or_oos = [i for i in analysis.items if i.status in (StockStatus.OUT_OF_STOCK, StockStatus.LOW_STOCK)]
        overstock = [i for i in analysis.items if i.status == StockStatus.OVERSTOCK]

        asks_out_of_stock = any(k in q_lower for k in ("out of stock", "stockout", "zero", "empty"))
        asks_low_or_reorder = any(k in q_lower for k in ("low", "reorder", "replenish", "order first", "urgent", "critical", "shortage"))
        asks_overstock = any(k in q_lower for k in ("overstock", "excess", "too much", "tying up cash"))
        asks_cost_or_summary = any(k in q_lower for k in ("cost", "budget", "spend", "total", "summary", "how many", "inventory", "stock", "product", "sku"))

        relevant_skus: list[str] = []
        referenced_metrics: Dict[str, Any] = {}
        answer_parts: list[str] = []

        if matched_items:
            for item in matched_items[:5]:
                relevant_skus.append(item.sku)
                cost_str = f", est. reorder cost {format_inr(item.estimated_reorder_cost)}" if item.estimated_reorder_cost is not None else ""
                answer_parts.append(
                    f"{item.sku} ({item.name}): {item.current_quantity} {item.unit} on hand "
                    f"(status: {item.status.value}, reorder point: {item.reorder_point}, "
                    f"recommended reorder: {item.recommended_reorder_quantity}{cost_str})."
                )
            referenced_metrics["matched_products"] = len(matched_items)

        if asks_out_of_stock:
            if out_of_stock:
                for item in out_of_stock:
                    if item.sku not in relevant_skus:
                        relevant_skus.append(item.sku)
                sku_list = ", ".join(f"{i.sku} ({i.name})" for i in out_of_stock)
                answer_parts.append(f"Out-of-stock items ({len(out_of_stock)}): {sku_list}.")
            else:
                answer_parts.append("No products are currently out of stock (0 units).")
            referenced_metrics["out_of_stock_count"] = analysis.out_of_stock_count

        if asks_low_or_reorder:
            target_low_items = low_only if asks_out_of_stock else low_or_oos
            if target_low_items:
                for item in target_low_items:
                    if item.sku not in relevant_skus:
                        relevant_skus.append(item.sku)
                prioritized = sorted(target_low_items, key=lambda i: (0 if i.status == StockStatus.OUT_OF_STOCK else 1, i.current_quantity))
                details = "; ".join(
                    f"{i.sku} ({i.name}: {i.current_quantity}/{i.reorder_point} {i.unit}, reorder {i.recommended_reorder_quantity} {i.unit})"
                    for i in prioritized[:5]
                )
                label = "low-stock item(s)" if asks_out_of_stock else "item(s) need reordering"
                answer_parts.append(
                    f"{len(target_low_items)} {label} ({analysis.total_recommended_reorder_units} total reorder units, "
                    f"est. {format_inr(analysis.estimated_total_reorder_cost)}): {details}."
                )
            elif not (asks_out_of_stock and out_of_stock):
                answer_parts.append("No items are currently at or below their reorder point.")
            else:
                answer_parts.append("No additional low-stock items above 0 units.")
            referenced_metrics["low_stock_count"] = analysis.low_stock_count
            referenced_metrics["total_recommended_reorder_units"] = analysis.total_recommended_reorder_units
            referenced_metrics["estimated_total_reorder_cost"] = analysis.estimated_total_reorder_cost

        if asks_overstock:
            if overstock:
                for item in overstock:
                    if item.sku not in relevant_skus:
                        relevant_skus.append(item.sku)
                sku_list = ", ".join(f"{i.sku} ({i.name}: {i.current_quantity} {i.unit})" for i in overstock)
                answer_parts.append(f"Overstocked items ({len(overstock)}): {sku_list}.")
            else:
                answer_parts.append("No products are currently flagged as overstocked.")
            referenced_metrics["overstock_count"] = analysis.overstock_count

        if not answer_parts and asks_cost_or_summary:
            answer_parts.append(
                f"Deterministic catalog summary: {analysis.total_products} product(s), "
                f"{analysis.total_inventory_units} total units, {analysis.out_of_stock_count} out of stock, "
                f"{analysis.low_stock_count} at/below reorder point, "
                f"total recommended reorder {analysis.total_recommended_reorder_units} units "
                f"(est. {format_inr(analysis.estimated_total_reorder_cost)})."
            )
            referenced_metrics = {
                "total_products": analysis.total_products,
                "total_inventory_units": analysis.total_inventory_units,
                "out_of_stock_count": analysis.out_of_stock_count,
                "low_stock_count": analysis.low_stock_count,
                "estimated_total_reorder_cost": analysis.estimated_total_reorder_cost,
            }

        if not answer_parts:
            answer_text = (
                "This question cannot be answered from the available deterministic inventory catalog data. "
                "Rule-based fallback can only report current product stock levels, stock statuses "
                "(out-of-stock, low-stock, overstock), recommended reorder quantities, and estimated reorder costs."
            )
            referenced_metrics = {
                "total_products": analysis.total_products,
                "out_of_stock_count": analysis.out_of_stock_count,
                "low_stock_count": analysis.low_stock_count,
            }
        else:
            answer_text = " ".join(answer_parts)

        return AgentQueryResponse(
            answer=answer_text,
            relevant_skus=relevant_skus,
            referenced_metrics=referenced_metrics,
            suggested_followups=[
                "Which items are critically low or out of stock?",
                "What is our total recommended reorder cost?",
                "Do we have any overstocked items?",
            ],
            is_ai_generated=False,
            fallback_reason=reason,
        )

    def generate_inventory_insights(
        self, category: Optional[str] = None, allow_fallback: bool = False
    ) -> InventoryInsightsResponse:
        """
        Generate executive operational insights for the retail shop owner
        using deterministic inventory analysis data as ground truth.
        """
        # Step 1: Obtain deterministic ground-truth analysis
        analysis = self.analysis_service.analyze_inventory(category=category)

        try:
            self._ensure_gemini_configured()
        except GeminiUnavailableError as exc:
            if allow_fallback:
                logger.warning("Gemini unconfigured; returning deterministic fallback insights.")
                return self._build_deterministic_insights_fallback(
                    analysis=analysis,
                    reason="Gemini AI service is not configured; showing rule-based deterministic briefing.",
                )
            raise

        # Prepare context payload
        context_data = {
            "catalog_overview": {
                "total_products": analysis.total_products,
                "total_inventory_units": analysis.total_inventory_units,
                "out_of_stock_count": analysis.out_of_stock_count,
                "low_stock_count": analysis.low_stock_count,
                "normal_stock_count": analysis.normal_stock_count,
                "overstock_count": analysis.overstock_count,
                "total_recommended_reorder_units": analysis.total_recommended_reorder_units,
                "estimated_total_reorder_cost": analysis.estimated_total_reorder_cost,
            },
            "items": [
                {
                    "sku": item.sku,
                    "name": item.name,
                    "category": item.category,
                    "quantity": item.current_quantity,
                    "reorder_point": item.reorder_point,
                    "unit": item.unit,
                    "unit_cost": item.unit_cost,
                    "status": item.status.value,
                    "recommended_reorder_quantity": item.recommended_reorder_quantity,
                    "estimated_reorder_cost": item.estimated_reorder_cost,
                    "deterministic_reason": item.reason,
                }
                for item in analysis.items
            ],
        }

        system_instruction = (
            "You are ShopOps Agent, an AI operations advisor for small retail businesses. "
            "Your task is to analyze the provided deterministic inventory status and deliver concise, "
            "actionable insights for the store owner. "
            "RULES: "
            "1. Ground your response strictly on the provided numbers; NEVER invent products or alter recommended quantities. "
            "2. Highlight out-of-stock items as urgent priority. "
            "3. Explain the business importance of reorders and warn if overstock is tying up cash. "
            "4. Format all monetary amounts in Indian Rupees (INR / ₹) without converting numeric values. "
            "5. Respond with valid JSON matching the exact schema."
        )

        prompt = (
            f"Here is the store's current deterministic inventory analysis:\n"
            f"{json.dumps(context_data, indent=2)}\n\n"
            f"Provide an executive summary, critical alerts, reorder guidance, overstock advice, and "
            f"top action items for the owner today."
        )

        client = self.get_client()

        try:
            response = self._call_gemini_with_retry(
                client=client,
                model=settings.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
                action_name="request",
            )
            raw_text = getattr(response, "text", "") or "{}"
            parsed = _parse_json_response(raw_text)
            return InventoryInsightsResponse(**parsed)
        except GeminiServiceError as exc:
            if allow_fallback:
                logger.warning("Gemini insights failed (%s); returning deterministic fallback.", exc)
                return self._build_deterministic_insights_fallback(
                    analysis=analysis,
                    reason="Gemini AI is temporarily unavailable; showing rule-based deterministic briefing.",
                )
            raise
        except Exception as exc:
            if allow_fallback:
                logger.warning("Gemini insights failed (%s); returning deterministic fallback.", exc)
                return self._build_deterministic_insights_fallback(
                    analysis=analysis,
                    reason="Gemini AI is temporarily unavailable; showing rule-based deterministic briefing.",
                )
            raise GeminiServiceError(f"Failed to parse structured insights from Gemini response: {str(exc)}") from exc

    def answer_inventory_query(
        self, query: str, category: Optional[str] = None, allow_fallback: bool = False
    ) -> AgentQueryResponse:
        """
        Answer natural language questions about store inventory.
        Strictly constrained to the store's inventory records and deterministic metrics.
        """
        analysis = self.analysis_service.analyze_inventory(category=category)

        try:
            self._ensure_gemini_configured()
        except GeminiUnavailableError as exc:
            if allow_fallback:
                logger.warning("Gemini unconfigured; returning deterministic fallback query answer.")
                return self._build_deterministic_query_fallback(
                    query=query,
                    analysis=analysis,
                    reason="Gemini AI service is not configured; showing rule-based deterministic lookup.",
                )
            raise

        context_data = {
            "summary_metrics": {
                "total_products": analysis.total_products,
                "total_inventory_units": analysis.total_inventory_units,
                "out_of_stock_count": analysis.out_of_stock_count,
                "low_stock_count": analysis.low_stock_count,
                "overstock_count": analysis.overstock_count,
                "total_recommended_reorder_units": analysis.total_recommended_reorder_units,
                "estimated_total_reorder_cost": analysis.estimated_total_reorder_cost,
            },
            "products": [
                {
                    "sku": item.sku,
                    "name": item.name,
                    "category": item.category,
                    "quantity": item.current_quantity,
                    "reorder_point": item.reorder_point,
                    "unit_cost": item.unit_cost,
                    "status": item.status.value,
                    "recommended_reorder_quantity": item.recommended_reorder_quantity,
                }
                for item in analysis.items
            ],
        }

        system_instruction = (
            "You are ShopOps Agent, an AI inventory assistant for small retail business owners. "
            "You answer questions accurately, concisely, and practically based solely on the provided "
            "inventory records and analysis. "
            "CRITICAL CONSTRAINTS: "
            "1. NEVER invent, hallucinate, or assume products, quantities, prices, or suppliers not in the data. "
            "2. If an item or attribute is not found in the inventory data, explicitly state that it does not exist in the store catalog. "
            "3. Do not promise or perform any database writes, purchases, or modifications. "
            "4. Format all monetary amounts in Indian Rupees (INR / ₹) without converting numeric values. "
            "5. Return a valid JSON object matching the requested schema with keys: 'answer', 'relevant_skus', 'referenced_metrics', 'suggested_followups'."
        )

        prompt = (
            f"STORE INVENTORY DATA:\n"
            f"{json.dumps(context_data, indent=2)}\n\n"
            f"OWNER'S QUESTION:\n"
            f"\"{query}\"\n\n"
            f"Provide a clear answer, list any relevant SKUs mentioned, include referenced numeric metrics, "
            f"and provide 2-3 helpful follow-up questions."
        )

        client = self.get_client()

        try:
            response = self._call_gemini_with_retry(
                client=client,
                model=settings.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
                action_name="request",
            )
            raw_text = getattr(response, "text", "") or "{}"
            parsed = _parse_json_response(raw_text)
            return AgentQueryResponse(**parsed)
        except GeminiServiceError as exc:
            if allow_fallback:
                logger.warning("Gemini query failed (%s); returning deterministic fallback.", exc)
                return self._build_deterministic_query_fallback(
                    query=query,
                    analysis=analysis,
                    reason="Gemini AI is temporarily unavailable; showing rule-based deterministic lookup.",
                )
            raise
        except Exception as exc:
            if allow_fallback:
                logger.warning("Gemini query failed (%s); returning deterministic fallback.", exc)
                return self._build_deterministic_query_fallback(
                    query=query,
                    analysis=analysis,
                    reason="Gemini AI is temporarily unavailable; showing rule-based deterministic lookup.",
                )
            raise GeminiServiceError(f"Failed to parse Q&A response from Gemini: {str(exc)}") from exc


def get_inventory_agent_service(
    analysis_service: InventoryAnalysisService = Depends(get_inventory_analysis_service),
) -> InventoryAgentService:
    """Dependency provider for InventoryAgentService."""
    return InventoryAgentService(analysis_service=analysis_service)
