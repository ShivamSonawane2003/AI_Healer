## API 1 — Compare HTML / Broken Selector Detection

```http
POST /api/v1/compare/html/
```

### Form Fields

| Field | Required | Description |
|---|---:|---|
| `previous_html_path` | Yes | Server path to the old working HTML file |
| `current_html_path` | Yes | Server path to the new/current HTML file |
| `selectors` | No | JSON array of selectors. Use `[]` for auto-discovery |
| `framework` | No | Test framework name, for example `playwright` |
| `auto_discover` | No | Set `true` to let the API discover broken selectors automatically |

### Curl Example

```bash
curl --location 'http://localhost:8000/api/v1/compare/html/' \
--header 'X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633' \
--form 'previous_html_path="/app/test_data/Admin Dashboard.html"' \
--form 'current_html_path="/app/test_data/Admin_Dashboard_broken_selectors.html"' \
--form 'selectors="[]"' \
--form 'framework="playwright"' \
--form 'auto_discover="true"'
```

### Response

```json
{
  "compare_id": "4cb629d2-54b7-4250-9497-89fad55731f8",
  "total_discovered": 10,
  "broken_count": 10,
  "broken_elements": [
    {
      "broken_selector": "#root",
      "element_label": "App Root",
      "selector_id": "sel_0367befb3b",
      "breakage_cause": "The root element's ID was changed from 'root' to 'app-root'.",
      "suggested_selector": "#app-root",
      "confidence": 0.7,
      "confidence_reason": "Similar ID (shared parts: root).",
      "suggested_code": "<div id=\"app-root\">...</div>",
      "diagnostic": "1) The test was targeting the root container via '#root'. 2) The ID was renamed to '#app-root'. 3) Update the selector to '#app-root' for stability."
    }
  ],
  "ai_summary": "10 selectors healed. 0 selectors removed. 10 selectors validated successfully."
}
```

### Response Fields

| Field | Description |
|---|---|
| `compare_id` | ID of the compare run saved by the API |
| `total_discovered` | Number of selectors processed |
| `broken_count` | Number of broken selectors found |
| `broken_elements` | List of broken selectors and healing suggestions |
| `ai_summary` | Short summary of healed, removed, and validated selectors |

---

## API 2 — Test Batch Analysis

```http
POST /api/v1/test/analyze-batch
```

### Request Fields

| Field | Required | Description |
|---|---:|---|
| `test_cases` | Yes | Array of test case objects (1 or more) |
| `test_cases[].test_case_id` | No | Unique ID for the test case |
| `test_cases[].test_name` | No | Name of the test function |
| `test_cases[].traceback` | Yes | Full traceback/error output from the test runner |
| `test_cases[].test_code` | No | Source code of the test function |
| `test_cases[].artifacts.network_log` | No | HTTP request/response log (text or JSON) |
| `test_cases[].artifacts.playwright_log` | No | Playwright browser automation log |
| `test_cases[].artifacts.console_log` | No | Browser console output |
| `options.generate_fix` | No | Set `true` to generate code fixes (default `true`) |

### Failure Types

| Type | Trigger | Fix |
|---|---|---|
| `backend_api_failure` | 5xx in network log | `not_applicable` |
| `auth_failure` | 401/403 in network log | `not_applicable` |
| `selector_broken` | Selector not found in playwright log | `needs_html` |
| `timeout` | TimeoutError in traceback | LLM generates fix |
| `assertion_failure` | AssertionError in traceback | LLM generates fix |
| `database_error` | DB keywords (deadlock, OperationalError) | `not_applicable` |
| `syntax_import_error` | SyntaxError/ImportError/ModuleNotFoundError | Deterministic fix |

### Curl Example

```bash
curl --location 'http://localhost:8000/api/v1/test/analyze-batch' \
--header 'Content-Type: application/json' \
--header 'X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633' \
--data '{
  "test_cases": [
    {
      "test_case_id": "TC-HARD-001",
      "test_name": "test_checkout_flow",
      "traceback": "FAILED tests/e2e/test_checkout.py::test_checkout_flow\n\n    response = page.request.post(\"/api/v3/checkout\", data=cart_payload)\n>   assert response.status == 200\nE   AssertionError: assert 500 == 200\n\ntests/e2e/test_checkout.py:47: AssertionError",
      "test_code": "def test_checkout_flow(page, auth_token):\n    cart_payload = {\"items\": [{\"sku\": \"PROD-889\", \"qty\": 3}], \"coupon\": \"SAVE20\"}\n    response = page.request.post(\"/api/v3/checkout\", data=cart_payload)\n    assert response.status == 200",
      "artifacts": {
        "network_log": "POST /api/v3/checkout => 500 Internal Server Error\nResponse Body: {\"error\":\"InventoryAllocationException\",\"message\":\"SKU PROD-889 has 0 units available\"}",
        "console_log": "[ERROR] Checkout failed: InventoryAllocationException\n[ERROR] Stack: at OrderService.allocateInventory (order-service.js:142)"
      }
    }
  ],
  "options": {"generate_fix": true}
}'
```

### Response

```json
{
  "batch_id": "90cf4286-830f-4b7d-9daa-fc99ba254124",
  "total_cases": 1,
  "results": [
    {
      "test_case_id": "TC-HARD-001",
      "test_name": "test_checkout_flow",
      "failure_type": "backend_api_failure",
      "confidence": 0.97,
      "backend_involved": true,
      "root_cause": "The test failed due to a 500 Internal Server Error during the /api/v3/checkout POST request, triggered by an InventoryAllocationException (SKU PROD-889 has 0 units available). The Browser Console traces the failure to OrderService.allocateInventory (order-service.js:142). This is a backend inventory constraint, not a test logic issue.",
      "evidence": [
        {"source": "network_log", "fact": "POST /api/v3/checkout → HTTP 500"},
        {"source": "console_log", "fact": "[ERROR] Checkout failed: InventoryAllocationException"},
        {"source": "traceback", "fact": "AssertionError: assert 500 == 200"}
      ],
      "fix_status": "not_applicable",
      "recommendation": "Backend returned 5xx on /api/v3/checkout. Do NOT change test code — investigate backend service logs."
    }
  ]
}
```

### Response Fields

| Field | Description |
|---|---|
| `batch_id` | Unique ID for this batch analysis run |
| `total_cases` | Number of test cases submitted |
| `results[].test_case_id` | Test case ID from the request |
| `results[].test_name` | Test function name |
| `results[].failure_type` | Classification type (see Failure Types table) |
| `results[].confidence` | Classification confidence (0.0–1.0) |
| `results[].backend_involved` | `true` when server-side issue (only present when true) |
| `results[].selector_involved` | `true` when UI selector is broken (only present when true) |
| `results[].root_cause` | LLM-generated diagnostic citing specific evidence from logs |
| `results[].evidence` | Key facts: `source` (which log) + `fact` (what was found) |
| `results[].fix_status` | `generated`, `not_applicable`, `needs_html`, or `no_fix` |
| `results[].fixed_code` | Fixed code snippet (only present when fix is generated) |
| `results[].fix_explanation` | What the fix does (only present when relevant) |
| `results[].recommendation` | Actionable next step for the developer |
