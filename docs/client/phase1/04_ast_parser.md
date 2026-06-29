# Module 4 — AST Parser

**Phase:** 1 | **Week:** 4  
**Files:** `src/core/processing/ast_parser.py`, `src/core/patching/ast_modifier.py`, `src/core/processing/html_parser.py`

---

## What Was Built

The AST (Abstract Syntax Tree) Parser enables AI-Healer to understand and surgically modify source code — not just HTML. When a selector needs to be updated in a test file (e.g., a Playwright `.py` file or a Cypress `.ts` file), the AST Parser ensures the change is applied precisely to the right string literal without touching surrounding code.

---

## Why an AST Parser?

The naive approach to applying a fix is string replacement:

```python
# Naive string replace — dangerous
new_code = old_code.replace('#login-form', 'form.login-container')
```

This breaks if the selector string appears in a comment, in a different context, or as part of a longer string. It also cannot distinguish between the selector being tested and a selector used elsewhere in the same file.

The AST approach parses the source code into a tree of nodes, locates the exact string literal that matches the old selector, and replaces only that token:

```python
# AST approach — surgical
modifier = ASTModifier()
new_code = modifier.replace_string_literal(
    source_code=original,
    language="python",
    old_value="#login-form",
    new_value="form.login-container"
)
# Only replaces the selector string — nothing else changes
```

---

## Structural Hash Generation

Each snapshot is given a **structural hash** — a fingerprint of the DOM's shape independent of its content:

```python
# Two pages with different text but same structure → same hash
# Two pages with same text but restructured DOM → different hash

dom_hash = hashlib.sha256(html_content.encode()).hexdigest()
```

**Purpose of the structural hash:**
1. **Deduplication** — if the same page is crawled twice and nothing changed, the snapshot is not duplicated
2. **Change detection** — comparing the hash of a new snapshot to the stored hash immediately reveals whether the DOM changed
3. **Healing trigger** — if `old_hash != new_hash`, previously-working selectors need to be re-validated

---

## ASTModifier — Source File Patching

When the healing pipeline produces a fix and the user chooses to apply it to their source file, `ASTModifier` makes the change:

**Supported file types:**
- Python test files (`.py`) — pytest, unittest, Playwright Python
- JavaScript/TypeScript test files (`.js`, `.ts`, `.jsx`, `.tsx`) — Cypress, Jest, Playwright JS
- HTML files (`.html`) — direct HTML selector references

**How it works:**

```
Source File
    ↓
Parse into AST
    ↓
Traverse nodes looking for StringLiteral matching old_value
    ↓
Replace token value with new_value
    ↓
Reconstruct source code (preserving indentation, comments, formatting)
    ↓
Write back to file
    ↓
Generate unified diff for review
```

---

## Generated Diff Output

Every patch application produces a unified diff for the user to review:

```diff
--- original
+++ patched
@@ -14,7 +14,7 @@
 def test_login_flow(page):
     page.goto("https://app.example.com/login")
-    page.click("#login-form button.submit-btn")
+    page.click("button[data-testid='login-submit-btn']")
     assert page.url == "https://app.example.com/dashboard"
```

The diff is stored in the `patches` database table and returned in the API response. No file is ever modified without the user reviewing and explicitly requesting the application.

---

## HTML Parser

`src/core/processing/html_parser.py` provides utilities for working with HTML beyond simple string operations:

- Extract all selectors from an HTML snippet
- Test whether a CSS or XPath selector matches any element in the DOM
- Extract the surrounding context (parent elements) around a matched element
- Count elements matching a selector (used in stability scoring)

---

## Integration with the Healing Pipeline

```
Broken Selector Detected
         ↓
LLM generates replacement selector: "button[data-testid='login-submit-btn']"
         ↓
Patch record created in DB:
    old_value = "#login-form button.submit-btn"
    new_value  = "button[data-testid='login-submit-btn']"
    status     = "proposed"
         ↓
User reviews patch via API
         ↓
User calls POST /api/v1/validate/ → Patch applied to file via ASTModifier
    status → "applied"
```

The system **never automatically modifies source files**. Every patch goes through `proposed → validated` before being written to disk.
