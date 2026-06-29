# Module 12 — Failure Summary Report

**Phase:** 3 | **Week:** 12  
**Files:** `src/api/v1/reports.py`, `src/core/reporting/summary_generator.py`, `src/api/schemas/reports.py`

---

## What Was Built

The Failure Summary Report aggregates selector health and test failure data across all snapshots and jobs, generating a structured report that gives QA teams and project managers an at-a-glance view of the system's health and healing activity.

---

## Why a Summary Report?

Individual API endpoints answer "what happened to this one selector?" The Summary Report answers the management-level questions:

- How many selectors are currently broken across all tracked pages?
- How many were successfully healed this week?
- Which pages have the most unstable selectors?
- What is the overall healing success rate?
- Are there selectors that repeatedly break and get healed? (instability signal)

---

## Report Endpoints

### `GET /api/v1/reports/summary`

Returns a full system-wide health report:

```json
{
  "generated_at": "2025-12-10T14:32:00Z",
  "period": "last_7_days",
  "overall_health": {
    "total_selectors_tracked": 247,
    "currently_broken": 12,
    "healed_this_period": 34,
    "healing_success_rate": 0.94,
    "avg_confidence_score": 0.87
  },
  "by_url": [
    {
      "url": "https://app.example.com/login",
      "selectors_tracked": 18,
      "broken": 2,
      "healed_this_period": 5,
      "last_snapshot": "2025-12-10T12:00:00Z"
    }
  ],
  "recent_healings": [
    {
      "selector_id": "uuid...",
      "broken_selector": "#login-form button.submit-btn",
      "healed_selector": "button[data-testid='login-submit-btn']",
      "confidence": 0.94,
      "healed_at": "2025-12-10T13:45:00Z",
      "url": "https://app.example.com/login"
    }
  ],
  "failure_patterns": [
    {
      "pattern": "Class-based selectors with hash suffixes",
      "occurrence_count": 23,
      "recommendation": "Add data-testid attributes to frequently-healed elements"
    }
  ]
}
```

### `GET /api/v1/reports/selector-health`

Returns per-selector health breakdown:

```json
{
  "selectors": [
    {
      "selector": "#login-form button.submit-btn",
      "url": "https://app.example.com/login",
      "status": "broken",
      "last_seen_working": "2025-12-08T09:00:00Z",
      "heal_attempts": 3,
      "current_replacement": "button[data-testid='login-submit-btn']",
      "confidence": 0.94,
      "stability_score": 0.32
    }
  ]
}
```

The `stability_score` indicates how often this selector has historically needed healing — low scores flag selectors that should be permanently replaced by the development team.

---

## Summary Generator

The `SummaryGenerator` class aggregates data from the database:

```python
class SummaryGenerator:
    async def generate_system_summary(self, period_days: int = 7) -> dict:
        # 1. Count active/broken selectors by URL
        selector_counts = await self.selector_repo.get_health_counts()

        # 2. Count healing jobs by status in the period
        heal_stats = await self.job_repo.get_healing_stats(since=cutoff_date)

        # 3. Get recent successful healings
        recent = await self.patch_repo.get_recent_patches(limit=20, status="applied")

        # 4. Detect common failure patterns
        patterns = self._detect_patterns(broken_selectors)

        return {merged report dict}
```

---

## Failure Pattern Detection

The report includes pattern analysis — common reasons why selectors break:

| Pattern | Detection Rule | Recommendation |
|---------|---------------|----------------|
| Hash-suffixed classes | `re.search(r'__[a-z0-9]{5,}$', class_name)` | Use data-testid |
| Timestamp IDs | `re.search(r'\d{10,}', id_value)` | Use aria-label |
| Positional selectors | `nth-child` or `nth-of-type` | Use semantic attributes |
| Generic class names | `.btn`, `.input`, `.container` | Add specificity |

Patterns with 5+ occurrences trigger a recommendation in the report.

---

## Exporting Reports

Reports are returned as JSON from the API. Teams can export them to their preferred format:

```python
# Export to CSV for sharing with the client
import requests, csv

report = requests.get("http://localhost:8000/api/v1/reports/summary").json()

with open("healing_report.csv", "w") as f:
    writer = csv.DictWriter(f, fieldnames=["url", "broken", "healed", "success_rate"])
    writer.writeheader()
    for row in report["by_url"]:
        writer.writerow({
            "url": row["url"],
            "broken": row["broken"],
            "healed": row["healed_this_period"],
            "success_rate": row["healed_this_period"] / max(row["broken"] + row["healed_this_period"], 1),
        })
```
