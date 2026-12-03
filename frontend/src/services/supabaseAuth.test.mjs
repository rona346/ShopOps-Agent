/**
 * Unit tests for frontend Supabase authentication, token management, and 401 reactive retry.
 * Executed with Node.js built-in test runner (node --test).
 */

import test from 'node:test';
import assert from 'node:assert/strict';

// Mock browser localStorage
const mockStorage = new Map();
global.localStorage = {
  getItem: (key) => mockStorage.get(key) || null,
  setItem: (key, val) => mockStorage.set(key, String(val)),
  removeItem: (key) => mockStorage.delete(key),
  clear: () => mockStorage.clear(),
};
global.window = {};

// Constant storage keys matching frontend/src/services/supabaseAuth.ts
const ACCESS_TOKEN_KEY = 'shopops_auth_token';
const REFRESH_TOKEN_KEY = 'shopops_refresh_token';
const EXPIRES_AT_KEY = 'shopops_token_expires_at';

function isSupabaseConfigured(url, key) {
  return Boolean(
    url &&
    url.trim() &&
    !url.includes('your_supabase') &&
    key &&
    key.trim() &&
    !key.includes('your_supabase')
  );
}

function storeAuthSession(session) {
  localStorage.setItem(ACCESS_TOKEN_KEY, session.access_token);
  if (session.refresh_token) {
    localStorage.setItem(REFRESH_TOKEN_KEY, session.refresh_token);
  }
  if (session.expires_in) {
    const expiresAt = Date.now() + session.expires_in * 1000;
    localStorage.setItem(EXPIRES_AT_KEY, expiresAt.toString());
  }
}

function clearAuthSession() {
  localStorage.removeItem(ACCESS_TOKEN_KEY);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
  localStorage.removeItem(EXPIRES_AT_KEY);
}

function isTokenExpired() {
  const expiresAt = localStorage.getItem(EXPIRES_AT_KEY);
  if (!expiresAt) return false;
  return Date.now() > (parseInt(expiresAt, 10) - 60000);
}

async function refreshSupabaseToken(supabaseUrl, supabaseKey) {
  const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
  if (!refreshToken || !isSupabaseConfigured(supabaseUrl, supabaseKey)) {
    return null;
  }

  const endpoint = `${supabaseUrl.replace(/\/$/, '')}/auth/v1/token?grant_type=refresh_token`;
  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        apikey: supabaseKey,
      },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });

    if (!response.ok) {
      clearAuthSession();
      return null;
    }

    const data = await response.json();
    storeAuthSession({
      access_token: data.access_token,
      refresh_token: data.refresh_token,
      expires_in: data.expires_in,
    });

    return data.access_token;
  } catch {
    return null;
  }
}

class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `API request failed with status ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

/**
 * Simulates request execution with proactive token refresh and reactive 401 retry,
 * matching frontend/src/services/api.ts request<T>().
 */
async function executeApiRequest(endpoint, options = {}, authContext) {
  let token = authContext.getAuthToken();

  // Proactive refresh before request if expired or within buffer
  if (token && authContext.isTokenExpired()) {
    const refreshed = await authContext.refreshSupabaseToken();
    if (refreshed) {
      token = refreshed;
    }
  }

  const url = `${authContext.apiBaseUrl}${endpoint}`;
  const authHeaders = token ? { Authorization: `Bearer ${token}` } : {};
  const headers = {
    'Content-Type': 'application/json',
    ...authHeaders,
    ...(options.headers || {}),
  };

  try {
    let response = await fetch(url, { ...options, headers });

    // Reactive retry on 401: attempt token refresh once
    if (response.status === 401 && token) {
      const refreshed = await authContext.refreshSupabaseToken();
      if (refreshed) {
        token = refreshed;
        const retryHeaders = {
          ...headers,
          Authorization: `Bearer ${refreshed}`,
        };
        response = await fetch(url, { ...options, headers: retryHeaders });
      }
    }

    if (!response.ok) {
      let detail = `Error ${response.status}: ${response.statusText}`;
      try {
        const errorData = await response.json();
        if (errorData.detail) {
          detail = typeof errorData.detail === 'string'
            ? errorData.detail
            : JSON.stringify(errorData.detail);
        }
      } catch {
        // Fall back to status text
      }

      if (response.status === 401 && typeof authContext.onUnauthorized === 'function') {
        authContext.onUnauthorized();
      }

      throw new ApiError(response.status, detail);
    }

    if (response.status === 204) {
      return {};
    }

    return await response.json();
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    throw new ApiError(0, err.message || 'Network error connecting to backend service');
  }
}

// ==========================================
// Test Suites
// ==========================================

test('isSupabaseConfigured detects valid vs placeholder configurations', () => {
  assert.equal(isSupabaseConfigured('', ''), false);
  assert.equal(isSupabaseConfigured('https://your_supabase.co', 'key'), false);
  assert.equal(isSupabaseConfigured('https://xyz.supabase.co', 'your_supabase_anon_key'), false);
  assert.equal(isSupabaseConfigured('https://xyz.supabase.co', 'valid-anon-key-123'), true);
});

test('storeAuthSession and clearAuthSession manage token lifecycle', () => {
  mockStorage.clear();
  storeAuthSession({
    access_token: 'mock-access-token-abc',
    refresh_token: 'mock-refresh-token-xyz',
    expires_in: 3600,
  });

  assert.equal(localStorage.getItem(ACCESS_TOKEN_KEY), 'mock-access-token-abc');
  assert.equal(localStorage.getItem(REFRESH_TOKEN_KEY), 'mock-refresh-token-xyz');
  assert.ok(localStorage.getItem(EXPIRES_AT_KEY));

  assert.equal(isTokenExpired(), false);

  clearAuthSession();
  assert.equal(localStorage.getItem(ACCESS_TOKEN_KEY), null);
  assert.equal(localStorage.getItem(REFRESH_TOKEN_KEY), null);
  assert.equal(localStorage.getItem(EXPIRES_AT_KEY), null);
});

test('isTokenExpired returns true when token is expired or within 60s buffer', () => {
  mockStorage.clear();
  // Expired 1 hour ago
  localStorage.setItem(EXPIRES_AT_KEY, (Date.now() - 3600000).toString());
  assert.equal(isTokenExpired(), true);

  // Expiring in 30 seconds (within 60s buffer)
  localStorage.setItem(EXPIRES_AT_KEY, (Date.now() + 30000).toString());
  assert.equal(isTokenExpired(), true);

  // Fresh token expiring in 1 hour
  localStorage.setItem(EXPIRES_AT_KEY, (Date.now() + 3600000).toString());
  assert.equal(isTokenExpired(), false);
});

test('refreshSupabaseToken: successful refresh updates storage and returns new access token', async () => {
  mockStorage.clear();
  storeAuthSession({
    access_token: 'stale-access-token',
    refresh_token: 'valid-refresh-token-123',
    expires_in: 10,
  });

  const originalFetch = global.fetch;
  global.fetch = async (url, options) => {
    assert.match(url, /\/auth\/v1\/token\?grant_type=refresh_token/);
    assert.equal(options.method, 'POST');
    assert.equal(options.headers.apikey, 'test-anon-key');
    const body = JSON.parse(options.body);
    assert.equal(body.refresh_token, 'valid-refresh-token-123');

    return {
      ok: true,
      status: 200,
      json: async () => ({
        access_token: 'refreshed-access-token-789',
        refresh_token: 'new-refresh-token-999',
        expires_in: 3600,
      }),
    };
  };

  try {
    const result = await refreshSupabaseToken('https://test.supabase.co', 'test-anon-key');
    assert.equal(result, 'refreshed-access-token-789');
    assert.equal(localStorage.getItem(ACCESS_TOKEN_KEY), 'refreshed-access-token-789');
    assert.equal(localStorage.getItem(REFRESH_TOKEN_KEY), 'new-refresh-token-999');
    assert.equal(isTokenExpired(), false);
  } finally {
    global.fetch = originalFetch;
  }
});

test('refreshSupabaseToken: failed refresh (401/invalid) clears session and returns null', async () => {
  mockStorage.clear();
  storeAuthSession({
    access_token: 'expired-access-token',
    refresh_token: 'revoked-refresh-token',
    expires_in: 0,
  });

  const originalFetch = global.fetch;
  global.fetch = async () => {
    return {
      ok: false,
      status: 400,
      json: async () => ({ error: 'invalid_grant', message: 'Invalid Refresh Token' }),
    };
  };

  try {
    const result = await refreshSupabaseToken('https://test.supabase.co', 'test-anon-key');
    assert.equal(result, null);
    assert.equal(localStorage.getItem(ACCESS_TOKEN_KEY), null);
    assert.equal(localStorage.getItem(REFRESH_TOKEN_KEY), null);
    assert.equal(localStorage.getItem(EXPIRES_AT_KEY), null);
  } finally {
    global.fetch = originalFetch;
  }
});

test('refreshSupabaseToken: network error returns null without unhandled rejection', async () => {
  mockStorage.clear();
  storeAuthSession({
    access_token: 'some-access-token',
    refresh_token: 'some-refresh-token',
    expires_in: 3600,
  });

  const originalFetch = global.fetch;
  global.fetch = async () => {
    throw new Error('Network unreachable');
  };

  try {
    const result = await refreshSupabaseToken('https://test.supabase.co', 'test-anon-key');
    assert.equal(result, null);
  } finally {
    global.fetch = originalFetch;
  }
});

test('request 401 reactive retry: performs one-time retry with refreshed token on 401', async () => {
  mockStorage.clear();
  storeAuthSession({
    access_token: 'initial-stale-token',
    refresh_token: 'active-refresh-token',
    expires_in: 3600,
  });

  const calls = [];
  const originalFetch = global.fetch;
  global.fetch = async (url, options) => {
    calls.push({ url, options });

    // Call 1: Initial backend request -> 401 Unauthorized
    if (calls.length === 1) {
      assert.equal(options.headers.Authorization, 'Bearer initial-stale-token');
      return {
        ok: false,
        status: 401,
        statusText: 'Unauthorized',
        json: async () => ({ detail: 'Token has expired' }),
      };
    }

    // Call 2: Refresh call -> 200 with new token
    if (calls.length === 2) {
      assert.match(url, /\/auth\/v1\/token\?grant_type=refresh_token/);
      return {
        ok: true,
        status: 200,
        json: async () => ({
          access_token: 'new-valid-token-555',
          refresh_token: 'new-refresh-token-666',
          expires_in: 3600,
        }),
      };
    }

    // Call 3: Retried backend request -> 200 OK with new token
    if (calls.length === 3) {
      assert.equal(options.headers.Authorization, 'Bearer new-valid-token-555');
      return {
        ok: true,
        status: 200,
        json: async () => ({ status: 'success', data: [1, 2, 3] }),
      };
    }

    throw new Error('Unexpected extra call');
  };

  try {
    const authContext = {
      apiBaseUrl: 'https://shopops-backend.example.com',
      getAuthToken: () => localStorage.getItem(ACCESS_TOKEN_KEY),
      isTokenExpired: () => false,
      refreshSupabaseToken: () => refreshSupabaseToken('https://test.supabase.co', 'test-anon-key'),
      onUnauthorized: () => {},
    };

    const res = await executeApiRequest('/api/v1/inventory', {}, authContext);
    assert.deepEqual(res, { status: 'success', data: [1, 2, 3] });
    assert.equal(calls.length, 3); // 1 initial backend + 1 refresh + 1 retry backend
    assert.equal(localStorage.getItem(ACCESS_TOKEN_KEY), 'new-valid-token-555');
  } finally {
    global.fetch = originalFetch;
  }
});

test('request 401 reactive retry: prevents infinite retries when retried request also returns 401', async () => {
  mockStorage.clear();
  storeAuthSession({
    access_token: 'initial-stale-token',
    refresh_token: 'active-refresh-token',
    expires_in: 3600,
  });

  const calls = [];
  let unauthorizedDispatched = false;
  const originalFetch = global.fetch;

  global.fetch = async (url, options) => {
    calls.push({ url, options });

    // Call 1: Initial backend request -> 401 Unauthorized
    if (calls.length === 1) {
      return {
        ok: false,
        status: 401,
        statusText: 'Unauthorized',
        json: async () => ({ detail: 'Token expired' }),
      };
    }

    // Call 2: Refresh token call -> 200 OK
    if (calls.length === 2) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          access_token: 'second-token-still-rejected',
          refresh_token: 'new-refresh-token',
          expires_in: 3600,
        }),
      };
    }

    // Call 3: Retried backend request -> Still 401 Unauthorized
    if (calls.length === 3) {
      return {
        ok: false,
        status: 401,
        statusText: 'Unauthorized',
        json: async () => ({ detail: 'User account disabled' }),
      };
    }

    // If an infinite loop were present, call 4+ would happen
    throw new Error(`Infinite loop detected: called fetch ${calls.length} times`);
  };

  try {
    const authContext = {
      apiBaseUrl: 'https://shopops-backend.example.com',
      getAuthToken: () => localStorage.getItem(ACCESS_TOKEN_KEY),
      isTokenExpired: () => false,
      refreshSupabaseToken: () => refreshSupabaseToken('https://test.supabase.co', 'test-anon-key'),
      onUnauthorized: () => {
        unauthorizedDispatched = true;
      },
    };

    await assert.rejects(
      async () => {
        await executeApiRequest('/api/v1/inventory', {}, authContext);
      },
      (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 401);
        assert.match(err.detail, /User account disabled/);
        return true;
      }
    );

    // Exactly 3 calls: 1 initial request + 1 refresh + 1 retry (NO further calls)
    assert.equal(calls.length, 3);
    assert.equal(unauthorizedDispatched, true);
  } finally {
    global.fetch = originalFetch;
  }
});

test('request 401 reactive retry: aborts retry when token refresh fails', async () => {
  mockStorage.clear();
  storeAuthSession({
    access_token: 'initial-stale-token',
    refresh_token: 'invalid-refresh-token',
    expires_in: 3600,
  });

  const calls = [];
  let unauthorizedDispatched = false;
  const originalFetch = global.fetch;

  global.fetch = async (url, options) => {
    calls.push({ url, options });

    // Call 1: Initial backend request -> 401
    if (calls.length === 1) {
      return {
        ok: false,
        status: 401,
        statusText: 'Unauthorized',
        json: async () => ({ detail: 'Token signature invalid' }),
      };
    }

    // Call 2: Refresh attempt -> fails with 401
    if (calls.length === 2) {
      return {
        ok: false,
        status: 401,
        statusText: 'Unauthorized',
        json: async () => ({ error: 'invalid_grant' }),
      };
    }

    throw new Error('Unexpected extra call after failed refresh');
  };

  try {
    const authContext = {
      apiBaseUrl: 'https://shopops-backend.example.com',
      getAuthToken: () => localStorage.getItem(ACCESS_TOKEN_KEY),
      isTokenExpired: () => false,
      refreshSupabaseToken: () => refreshSupabaseToken('https://test.supabase.co', 'test-anon-key'),
      onUnauthorized: () => {
        unauthorizedDispatched = true;
      },
    };

    await assert.rejects(
      async () => {
        await executeApiRequest('/api/v1/inventory', {}, authContext);
      },
      (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.status, 401);
        assert.match(err.detail, /Token signature invalid/);
        return true;
      }
    );

    // Exactly 2 calls: 1 backend request + 1 failed refresh attempt. NO retry backend request.
    assert.equal(calls.length, 2);
    assert.equal(unauthorizedDispatched, true);
    // Session is cleared
    assert.equal(localStorage.getItem(ACCESS_TOKEN_KEY), null);
  } finally {
    global.fetch = originalFetch;
  }
});

// ==========================================
// AI Insights & Ask AI Deterministic Fallback Tests
// ==========================================
function buildInsightsEndpoint(category, allowFallback = true) {
  const params = new URLSearchParams();
  if (category) params.append('category', category);
  if (allowFallback) params.append('allow_fallback', 'true');
  const qs = params.toString();
  return `/api/v1/agent/insights${qs ? `?${qs}` : ''}`;
}

function buildQueryEndpoint(allowFallback = true) {
  const qs = allowFallback ? '?allow_fallback=true' : '';
  return `/api/v1/agent/query${qs}`;
}

function getAgentDisplayState(response) {
  const isFallback = response !== null && response.is_ai_generated === false;
  return {
    isFallback,
    insightsBadge: isFallback ? 'Rule-Based Fallback' : 'Gemini 3.8 Flash',
    queryBadge: isFallback ? 'Rule-Based Fallback' : 'Interactive Q&A',
    answerBadge: isFallback ? 'Rule-Based Answer' : 'Agent Answer',
    warningMessage: isFallback
      ? (response.fallback_reason || 'Gemini AI is temporarily unavailable. Showing deterministic rule-based insights from verified inventory data.')
      : null,
  };
}

test('AI agent API helpers append allow_fallback=true by default', () => {
  assert.equal(buildInsightsEndpoint(), '/api/v1/agent/insights?allow_fallback=true');
  assert.equal(
    buildInsightsEndpoint('Beverages', true),
    '/api/v1/agent/insights?category=Beverages&allow_fallback=true'
  );
  assert.equal(buildInsightsEndpoint(undefined, false), '/api/v1/agent/insights');
  assert.equal(buildQueryEndpoint(true), '/api/v1/agent/query?allow_fallback=true');
  assert.equal(buildQueryEndpoint(false), '/api/v1/agent/query');
});

test('Agent display state shows Gemini 3.8 Flash badge for normal AI responses', () => {
  const aiResponse = {
    summary: 'All stock healthy.',
    critical_alerts: [],
    reorder_advice: 'No action required.',
    action_items: [],
    is_ai_generated: true,
    fallback_reason: null,
  };
  const state = getAgentDisplayState(aiResponse);
  assert.equal(state.isFallback, false);
  assert.equal(state.insightsBadge, 'Gemini 3.8 Flash');
  assert.equal(state.queryBadge, 'Interactive Q&A');
  assert.equal(state.answerBadge, 'Agent Answer');
  assert.equal(state.warningMessage, null);
});

test('Agent display state shows Rule-Based Fallback badge and warning when is_ai_generated is false', () => {
  const fallbackResponse = {
    summary: 'Rule-based inventory summary: 3 products.',
    critical_alerts: ['COF-01: OUT OF STOCK'],
    reorder_advice: 'Reorder 20 units.',
    action_items: ['Create approval request for COF-01.'],
    is_ai_generated: false,
    fallback_reason: 'Gemini AI is temporarily unavailable; showing rule-based deterministic briefing.',
  };
  const state = getAgentDisplayState(fallbackResponse);
  assert.equal(state.isFallback, true);
  assert.equal(state.insightsBadge, 'Rule-Based Fallback');
  assert.equal(state.queryBadge, 'Rule-Based Fallback');
  assert.equal(state.answerBadge, 'Rule-Based Answer');
  assert.match(state.warningMessage, /temporarily unavailable/i);
});

// ==========================================
// Stop Generation, AbortError & Ask AI UX Tests
// ==========================================
async function executeApiRequestWithAbort(endpoint, options = {}, authContext) {
  const url = `${authContext.apiBaseUrl}${endpoint}`;
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  try {
    const response = await fetch(url, { ...options, headers });
    if (!response.ok) {
      throw new ApiError(response.status, `Error ${response.status}`);
    }
    return await response.json();
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw err;
    }
    if (err instanceof ApiError) {
      throw err;
    }
    throw new ApiError(0, err?.message || 'Network error connecting to backend service');
  }
}

function createAskController(queryAgentFn) {
  const state = {
    userQuery: '',
    queryLoading: false,
    queryResult: null,
    queryError: null,
    reqId: 0,
    controller: null,
  };

  async function ask(customQuery) {
    const queryToAsk = customQuery !== undefined ? customQuery : state.userQuery;
    if (customQuery !== undefined) {
      state.userQuery = customQuery;
    }
    if (!queryToAsk.trim() || queryToAsk.trim().length < 2) {
      state.queryError = 'Please enter a query with at least 2 characters.';
      return;
    }

    state.controller?.abort();
    const controller = new AbortController();
    state.controller = controller;
    const reqId = ++state.reqId;

    state.queryLoading = true;
    state.queryError = null;
    state.queryResult = null;

    try {
      const res = await queryAgentFn(queryToAsk.trim(), controller.signal);
      if (reqId !== state.reqId) return;
      state.queryResult = res;
    } catch (err) {
      if (err?.name === 'AbortError' || reqId !== state.reqId) return;
      state.queryError = err.message || 'Failed to query inventory assistant';
    } finally {
      if (reqId === state.reqId) {
        state.controller = null;
        state.queryLoading = false;
      }
    }
  }

  function stop() {
    state.reqId += 1;
    state.controller?.abort();
    state.controller = null;
    state.queryLoading = false;
  }

  return { state, ask, stop };
}

test('AbortError propagates without wrapping into ApiError(0)', async () => {
  const originalFetch = global.fetch;
  const controller = new AbortController();

  global.fetch = async (_url, opts) => {
    assert.equal(opts.signal, controller.signal);
    const err = new Error('The operation was aborted');
    err.name = 'AbortError';
    throw err;
  };

  try {
    controller.abort();
    await assert.rejects(
      async () => {
        await executeApiRequestWithAbort(
          '/api/v1/agent/query?allow_fallback=true',
          { method: 'POST', signal: controller.signal },
          { apiBaseUrl: 'https://shopops-backend.example.com' }
        );
      },
      (err) => err.name === 'AbortError' && !(err instanceof ApiError)
    );
  } finally {
    global.fetch = originalFetch;
  }
});

test('Stop cancels in-flight query, resets loading immediately, and allows resubmission', async () => {
  let resolveFirst;
  let callIndex = 0;

  const mockQueryAgent = async (q, signal) => {
    callIndex += 1;
    if (callIndex === 1) {
      return new Promise((resolve, reject) => {
        resolveFirst = resolve;
        signal.addEventListener('abort', () => {
          const err = new Error('Aborted');
          err.name = 'AbortError';
          reject(err);
        });
      });
    }
    return { answer: `Answer for: ${q}`, relevant_skus: [], referenced_metrics: {}, suggested_followups: [] };
  };

  const ctrl = createAskController(mockQueryAgent);
  const firstPromise = ctrl.ask('First question');
  assert.equal(ctrl.state.queryLoading, true);

  ctrl.stop();
  assert.equal(ctrl.state.queryLoading, false);
  assert.equal(ctrl.state.queryError, null);
  await firstPromise;

  // Immediate resubmission works
  await ctrl.ask('Second question');
  assert.equal(ctrl.state.queryLoading, false);
  assert.equal(ctrl.state.queryResult.answer, 'Answer for: Second question');
  if (resolveFirst) resolveFirst({ answer: 'Stale first answer' });
  assert.equal(ctrl.state.queryResult.answer, 'Answer for: Second question');
});

test('Stale response cannot overwrite newer query result', async () => {
  let resolveFirst;
  let callIndex = 0;

  const mockQueryAgent = async (q) => {
    callIndex += 1;
    if (callIndex === 1) {
      return new Promise((resolve) => {
        resolveFirst = resolve;
      });
    }
    return { answer: `Fresh: ${q}`, relevant_skus: [], referenced_metrics: {}, suggested_followups: [] };
  };

  const ctrl = createAskController(mockQueryAgent);
  const p1 = ctrl.ask('Older query');
  await ctrl.ask('Newer query');
  assert.equal(ctrl.state.queryResult.answer, 'Fresh: Newer query');

  // Late resolution of request 1 must be suppressed
  resolveFirst({ answer: 'Stale: Older query' });
  await p1;
  assert.equal(ctrl.state.queryResult.answer, 'Fresh: Newer query');
});

test('Suggested question populates userQuery immediately before API resolves and clears stale result on error', async () => {
  let rejectSecond;
  let callIndex = 0;

  const mockQueryAgent = async (q) => {
    callIndex += 1;
    if (callIndex === 1) {
      return { answer: `Ok: ${q}`, relevant_skus: ['COF-01'], referenced_metrics: {}, suggested_followups: [] };
    }
    return new Promise((_resolve, reject) => {
      rejectSecond = reject;
    });
  };

  const ctrl = createAskController(mockQueryAgent);
  await ctrl.ask('Which items are out of stock?');
  assert.equal(ctrl.state.userQuery, 'Which items are out of stock?');
  assert.equal(ctrl.state.queryResult.answer, 'Ok: Which items are out of stock?');

  // Start second query with suggested pill -> userQuery updates and previous queryResult clears immediately
  const p2 = ctrl.ask('What is our total recommended reorder cost?');
  assert.equal(ctrl.state.userQuery, 'What is our total recommended reorder cost?');
  assert.equal(ctrl.state.queryResult, null);

  rejectSecond(new Error('Service temporarily unavailable'));
  await p2;
  assert.equal(ctrl.state.queryResult, null);
  assert.equal(ctrl.state.queryError, 'Service temporarily unavailable');
});

// ==========================================
// INR Currency Formatting Tests
// ==========================================
const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatINR(amount) {
  if (amount === null || amount === undefined || !Number.isFinite(amount)) {
    return '—';
  }
  return inrFormatter.format(amount);
}

test('formatINR formats amounts in Indian Rupees using en-IN grouping', () => {
  assert.equal(formatINR(67.5), '₹67.50');
  assert.equal(formatINR(123456.78), '₹1,23,456.78');
  assert.equal(formatINR(0), '₹0.00');
});

test('formatINR returns em-dash for null, undefined, or non-finite values', () => {
  assert.equal(formatINR(null), '—');
  assert.equal(formatINR(undefined), '—');
  assert.equal(formatINR(NaN), '—');
});
