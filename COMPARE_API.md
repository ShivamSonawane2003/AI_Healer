# Compare API

Compare two HTML snapshots and return broken selectors with suggested fixes.

## Endpoint

```http
POST /api/v1/compare/html/
```

## Curl Example

```bash
curl --location 'http://localhost:8000/api/v1/compare/html/' \
--header 'X-API-Key: 6c7d55fc58cc003c64135527a1600dbec01c10314ab2a6e698e7fbae666f1633' \
--form 'previous_html_path="/app/test_data/Admin Dashboard.html"' \
--form 'current_html_path="/app/test_data/Admin_Dashboard_broken_selectors.html"' \
--form 'selectors="[]"' \
--form 'framework="playwright"' \
--form 'auto_discover="true"'
```

## Form Fields

| Field | Required | Description |
|---|---:|---|
| `previous_html_path` | Yes | Server path to the old working HTML file |
| `current_html_path` | Yes | Server path to the new/current HTML file |
| `selectors` | No | JSON array of selectors. Use `[]` for auto-discovery |
| `framework` | No | Test framework name, for example `playwright` |
| `auto_discover` | No | Set `true` to let the API discover broken selectors automatically |

## Sample Response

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
      "breakage_cause": "The root element's ID was changed from 'root' to 'app-root' to maintain semantic consistency with the new app structure, requiring an update to the selector in the test file.",
      "suggested_selector": "#app-root",
      "confidence": 0.7,
      "confidence_reason": "Similar ID (shared parts: root).",
      "suggested_code": "<div id=\"app-root\">...</div>",
      "diagnostic": "1) The test was targeting the root container of the application via the ID '#root'. 2) The ID was renamed to '#app-root' in the current HTML. 3) Update the selector to '#app-root' for stability."
    },
    {
      "broken_selector": "[data-testid=\"App\"]",
      "element_label": "App Container",
      "selector_id": "sel_2a2c0fe7b8",
      "breakage_cause": "The original selector targeted a root container with data-testid='App', but this element was replaced with data-testid='AppContainer'.",
      "suggested_selector": "[data-testid=\"AppContainer\"]",
      "confidence": 0.72,
      "confidence_reason": "Similar data-testid value ('App' → 'AppContainer').",
      "suggested_code": "<div class=\"App\" data-testid=\"AppContainer\">...</div>",
      "diagnostic": "1) The test was targeting the root application container via data-testid='App'. 2) The element was refactored to use data-testid='AppContainer'. 3) Replace the selector with [data-testid='AppContainer']."
    },
    {
      "broken_selector": "img.logo-image",
      "element_label": "Img Brand Logo",
      "selector_id": "sel_58ec85b534",
      "breakage_cause": "The logo image's class attribute was renamed from 'logo-image' to 'brand-logo' while maintaining the same structural position.",
      "suggested_selector": "img.brand-logo",
      "confidence": 0.65,
      "confidence_reason": "Same tag at same structural position (class-level match).",
      "suggested_code": "<img alt=\"Times Pro\" class=\"logo-image brand-logo\" src=\"./Admin Dashboard_files/logo.svg\"/>",
      "diagnostic": "1) The test was targeting the logo image using the class 'logo-image'. 2) The class was changed to 'brand-logo' in the current HTML. 3) Update the selector to 'img.brand-logo'."
    },
    {
      "broken_selector": "button.dropWrapper",
      "element_label": "Profile Drop Button",
      "selector_id": "sel_18230594ae",
      "breakage_cause": "The class attribute of the profile dropdown button was renamed from 'dropWrapper' to 'profileDropBtn'.",
      "suggested_selector": "button.profileDropBtn",
      "confidence": 0.9,
      "confidence_reason": "Visible text and tag matched in current HTML.",
      "suggested_code": "<button class=\"dropWrapper profileDropBtn\">...</button>",
      "diagnostic": "1) The test was targeting the profile dropdown button via the class 'dropWrapper'. 2) The class was refactored to 'profileDropBtn'. 3) Update the selector to 'button.profileDropBtn' for 90% confidence stability."
    },
    {
      "broken_selector": "span.courselist-count",
      "element_label": "Span Program Count Badge",
      "selector_id": "sel_984be839c3",
      "breakage_cause": "The element's class was renamed from 'courselist-count' to 'program-count-badge' while maintaining the same text content ('62').",
      "suggested_selector": "span.program-count-badge",
      "confidence": 0.65,
      "confidence_reason": "Same tag at same structural position (class-level match).",
      "suggested_code": "<span class=\"flex jc-center al-center courselist-count program-count-badge\">62</span>",
      "diagnostic": "1) The test was targeting the count badge element with class 'courselist-count'. 2) The class was refactored to 'program-count-badge'. 3) Update the selector to 'span.program-count-badge'."
    },
    {
      "broken_selector": "input.courselist-search-input",
      "element_label": "Search Field",
      "selector_id": "sel_6cdab6e9da",
      "breakage_cause": "The input element's class was updated from 'courselist-search-input' to 'search-field' while maintaining the same purpose.",
      "suggested_selector": "input.search-field",
      "confidence": 0.65,
      "confidence_reason": "Same tag at same structural position (class-level match).",
      "suggested_code": "<input class=\"inputBar courselist-search-input search-field\" placeholder=\"Search by Program Name\" value=\"\"/>",
      "diagnostic": "1) The test was targeting the search input field by its class 'courselist-search-input'. 2) The class was refactored to 'search-field'. 3) Update the selector to 'input.search-field'."
    },
    {
      "broken_selector": "button.courselist-header-left-createbtn",
      "element_label": "Courselist Header Left Addbtn",
      "selector_id": "sel_511d264a25",
      "breakage_cause": "The class attribute was updated from 'courselist-header-left-createbtn' to 'courselist-header-left-addbtn' while maintaining the same button text ('Create Course').",
      "suggested_selector": "button.courselist-header-left-addbtn",
      "confidence": 0.81,
      "confidence_reason": "Visible text and tag matched in current HTML.",
      "suggested_code": "<button class=\"... courselist-header-left-addbtn\" tabindex=\"0\" type=\"button\">Create Course</button>",
      "diagnostic": "1) The test was targeting the 'Create Course' button using the class 'courselist-header-left-createbtn'. 2) The class was refactored to 'courselist-header-left-addbtn'. 3) Replace the selector with 'button.courselist-header-left-addbtn'."
    },
    {
      "broken_selector": "div.more-option-container",
      "element_label": "Div Options Menu Trigger",
      "selector_id": "sel_188d0df535",
      "breakage_cause": "The class attribute was renamed from 'more-option-container' to 'options-menu-trigger' while maintaining the same structure.",
      "suggested_selector": "div.options-menu-trigger",
      "confidence": 0.65,
      "confidence_reason": "Same tag at same structural position (class-level match).",
      "suggested_code": "<div class=\"more-option-container flexbox-center pointer options-menu-trigger\">...</div>",
      "diagnostic": "1) The test was targeting a dropdown/options menu trigger element. 2) The class was renamed to 'options-menu-trigger'. 3) Update the selector to 'div.options-menu-trigger'."
    },
    {
      "broken_selector": "div.down-arrow",
      "element_label": "Div Expand Icon",
      "selector_id": "sel_3ac7fe4a68",
      "breakage_cause": "The class attribute was renamed from 'down-arrow' to 'expand-icon' while maintaining identical SVG structure.",
      "suggested_selector": "div.expand-icon",
      "confidence": 0.65,
      "confidence_reason": "Same tag at same structural position (class-level match).",
      "suggested_code": "<div class=\"down-arrow expand-icon\"><svg ...></svg></div>",
      "diagnostic": "1) The test was targeting a down-arrow icon within a course listing card. 2) The class was changed to 'expand-icon'. 3) Replace 'div.down-arrow' with 'div.expand-icon'."
    },
    {
      "broken_selector": "#toaster-portal",
      "element_label": "Notification Portal",
      "selector_id": "sel_9665f78822",
      "breakage_cause": "The element was renamed from #toaster-portal to #notification-portal while maintaining the same structure and purpose.",
      "suggested_selector": "#notification-portal",
      "confidence": 0.7,
      "confidence_reason": "Similar ID (shared parts: portal).",
      "suggested_code": "<div id=\"notification-portal\"><div data-rht-toaster=\"\" style=\"position: fixed; z-index: 9999; inset: 16px; pointer-events: none; height: 92dvh;\"></div></div>",
      "diagnostic": "1) The test was targeting the toaster notification portal via ID '#toaster-portal'. 2) The ID was changed to '#notification-portal'. 3) Update the selector to '#notification-portal' for stability."
    }
  ],
  "ai_summary": "10 selectors healed. 0 selectors removed. 10 selectors validated successfully."
}
```

## Response Fields

| Field | Description |
|---|---|
| `compare_id` | ID of the compare run saved by the API |
| `total_discovered` | Number of selectors processed |
| `broken_count` | Number of broken selectors found |
| `broken_elements` | List of broken selectors and healing suggestions |
| `ai_summary` | Short summary of healed, removed, and validated selectors |
