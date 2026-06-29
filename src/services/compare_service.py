"""
HTML Comparison Service — broken selector detection with AI analysis.

Given two HTML snapshots (previous working + current state), this service:
  1. Tests each explicit selector against the current HTML
  2. Auto-discovers important elements from previous_html and checks them
  3. Finds the closest matching element in current HTML for each broken selector
  4. Calls LLM with a targeted diff context to get suggested fixes + summary
"""

from __future__ import annotations

import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

# ── Stable attribute markers (worth checking) ─────────────────────────────────
_STABLE_ATTRS = ("data-testid", "data-cy", "data-test", "aria-label", "role", "name", "for")
_INTERACTIVE_TAGS = frozenset({"input", "button", "select", "textarea", "a", "label", "form"})
_CONTENT_TAGS = frozenset({"h1", "h2", "h3", "nav", "main", "table", "th", "td"})
_MAX_HTML_FOR_LLM = 80000  # chars per snapshot sent to LLM (Gemini 2.5 Flash: 1M token ctx)
_AUTO_DISCOVER_LIMIT = 10  # only used for ranking shortcut (see _rank_auto_discovered)
_SELECTOR_PATCH_ATTRS = {
    "id", "class", "name", "aria-label", "role", "data-testid", "href",
}


# ─────────────────────────────────────────────────────────────────────────────
# Public entry point
# ─────────────────────────────────────────────────────────────────────────────

async def compare_and_find_broken(
    previous_html: str,
    current_html: str,
    selectors: list[dict],  # [{"name", "selector", "selector_type"}, ...]
    url: Optional[str],
    framework: Optional[str],
    auto_discover: bool,
) -> dict:
    """
    Main comparison pipeline.

    Returns dict with keys:
      results, ai_summary, html_change_summary
    """
    from bs4 import BeautifulSoup

    # Use raw HTML for selector lookup (normalization can strip/alter IDs)
    # Use normalized HTML only for LLM context window
    curr_html_for_llm = _normalize(current_html)
    prev_html_for_llm = _normalize(previous_html)

    # Parse original HTMLs for accurate selector matching
    prev_soup = BeautifulSoup(previous_html, "lxml")
    curr_soup = BeautifulSoup(current_html, "lxml")

    results: list[dict] = []

    # ── A. Check explicit selectors ───────────────────────────────────────────
    for sel in selectors:
        result = _check_selector(
            name=sel["name"],
            selector=sel["selector"],
            sel_type=sel.get("selector_type", "css"),
            prev_soup=prev_soup,
            curr_soup=curr_soup,
            source="explicit",
        )
        results.append(result)
        logger.info(
            "[Compare] %s selector='%s' broken=%s",
            "BROKEN" if result["is_broken"] else "OK",
            sel["selector"],
            result["is_broken"],
        )

    # ── B. Auto-discover important elements from previous HTML ────────────────
    if auto_discover:
        discovered = _auto_discover(prev_soup, curr_soup, existing_selectors={
            r["original_selector"] for r in results
        })
        discovered_total = len(discovered)
        discovered = _rank_auto_discovered(discovered, current_html)
        results.extend(discovered)
        logger.info(
            "[Compare] Auto-discovered %d broken selectors (all will be healed)",
            len(discovered),
        )

    # ── C. Compute structural diff summary ────────────────────────────────────
    html_change_summary = _structural_diff(prev_soup, curr_soup)

    # ── D. Build LLM context for broken selectors ─────────────────────────────
    broken = [r for r in results if r["is_broken"]]
    ai_summary = ""

    if broken:
        # Try 3-agent pipeline (local Mistral) first; fall back to cloud LLM.
        # Pipeline raises if Ollama is offline — that's the signal to fall back.
        _agent_ok = False
        try:
            from src.agents.pipeline import AgentPipeline
            _pipeline = AgentPipeline()
            _agent_out = await _pipeline.run(
                broken_results=broken,
                prev_html=prev_html_for_llm,
                curr_html=curr_html_for_llm,
                url=url,
                framework=framework,
            )
            # Merge agent enrichments back into the main results list.
            # Only overwrite keys that the agent actually set (non-None values).
            _update_map = {
                u["original_selector"]: u
                for u in _agent_out.get("result_updates", [])
            }
            for r in results:
                upd = _update_map.get(r["original_selector"])
                if upd:
                    r.update({k: v for k, v in upd.items()
                               if v is not None and k != "original_selector"})
            ai_summary = _agent_out.get("ai_summary", "")
            _agent_ok = True
        except Exception as exc:
            logger.warning(
                "[Compare] Agent pipeline unavailable — falling back to cloud LLM: %s", exc
            )

        if not _agent_ok:
            try:
                ai_summary = await _llm_analyze(
                    broken_results=broken,
                    prev_html=prev_html_for_llm,
                    curr_html=curr_html_for_llm,
                    url=url,
                    framework=framework,
                )
            except Exception as exc2:
                logger.warning("[Compare] Cloud LLM also failed: %s", exc2)
                ai_summary = _fallback_summary(broken)

        for result in broken:
            result["suggested_code"] = _suggested_code_from_previous(result)
    else:
        ai_summary = "All checked selectors are healthy. No structural changes detected that affect selectors."

    return {
        "results": results,
        "ai_summary": ai_summary,
        "html_change_summary": html_change_summary,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Selector testing
# ─────────────────────────────────────────────────────────────────────────────

def _check_selector(
    name: Optional[str],
    selector: str,
    sel_type: str,
    prev_soup,
    curr_soup,
    source: str = "explicit",
) -> dict:
    """Test one selector. Returns result dict."""
    # Find element in previous HTML (expected to be there)
    prev_el = _find(prev_soup, selector, sel_type)
    prev_html_snippet = str(prev_el)[:400] if prev_el else None

    # Test in current HTML
    curr_el = _find(curr_soup, selector, sel_type)
    is_broken = curr_el is None

    # Find best match in current HTML if broken
    curr_match_html = None
    suggested_selector = None
    confidence = 1.0
    reason = "Selector still matches the DOM."
    confidence_reason = "Selector still matches the current HTML."

    if is_broken:
        confidence = 0.0
        reason = f"Selector '{selector}' found no matching element in current HTML."
        confidence_reason = "Selector matched previous HTML but did not match current HTML."

        if prev_el:
            match = _find_closest(prev_el, curr_soup)
            if match:
                curr_match_html = str(match["element"])[:400]
                suggested_selector = match["selector"]
                confidence = match["confidence"]
                confidence_reason = match["confidence_reason"]
                reason = (
                    f"Element no longer matches '{selector}'. "
                    f"Closest match found: {suggested_selector!r} "
                    f"(confidence {confidence:.0%})."
                )
            else:
                reason = (
                    f"Selector '{selector}' broken and no similar element found in current HTML. "
                    f"Element may have been removed."
                )
                confidence_reason = "No similar element was found in current HTML."

    return {
        "name": name,
        "original_selector": selector,
        "is_broken": is_broken,
        "reason": reason,
        "suggested_selector": suggested_selector,
        "confidence": confidence,
        "confidence_reason": confidence_reason,
        "previous_element_html": prev_html_snippet,
        "current_best_match_html": curr_match_html,
        "source": source,
    }


def _find(soup, selector: str, sel_type: str):
    """Return first matching element or None."""
    try:
        if sel_type == "xpath":
            # BeautifulSoup doesn't support XPath natively; use lxml
            import lxml.etree as ET
            tree = ET.fromstring(str(soup), ET.HTMLParser())
            results = tree.xpath(selector)
            return results[0] if results else None
        elif sel_type == "text":
            # Find by exact visible text
            return soup.find(string=lambda t: t and selector.lower() in t.lower())
        else:
            # CSS
            return soup.select_one(selector)
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Closest-match finder
# ─────────────────────────────────────────────────────────────────────────────

def _find_closest(prev_el, curr_soup) -> Optional[dict]:
    """
    Given an element from previous HTML, find the best matching element
    in current HTML. Returns {"element", "selector", "confidence"} or None.
    """
    from bs4 import Tag

    if not isinstance(prev_el, Tag):
        return None

    attrs = prev_el.attrs or {}
    tag = prev_el.name or "div"
    text = prev_el.get_text(strip=True)[:100]

    candidates: list[dict] = []

    # Strategy 1: Same data-testid / data-cy / data-test
    for attr in ("data-testid", "data-cy", "data-test"):
        val = attrs.get(attr, "")
        if isinstance(val, list):
            val = " ".join(val)
        val = val.strip()
        if val:
            sel = f'[{attr}="{val}"]'
            el = curr_soup.select_one(sel)
            if el:
                candidates.append({
                    "element": el,
                    "selector": sel,
                    "confidence": 0.97,
                    "confidence_reason": f"{attr} unchanged and selector matched current HTML.",
                })

    # Strategy 2: Same aria-label
    aria = attrs.get("aria-label", "")
    if isinstance(aria, list):
        aria = " ".join(aria)
    aria = aria.strip()
    if aria:
        sel = f'[aria-label="{aria}"]'
        el = curr_soup.select_one(sel)
        if el:
            candidates.append({
                "element": el,
                "selector": sel,
                "confidence": 0.95,
                "confidence_reason": "ARIA label unchanged and selector matched current HTML.",
            })

    # Strategy 3: Same id (if not dynamic)
    id_val = attrs.get("id", "")
    if isinstance(id_val, list):
        id_val = " ".join(id_val)
    id_val = id_val.strip()
    if id_val and not _is_dynamic_id(id_val):
        el = curr_soup.find(id=id_val)
        if el:
            candidates.append({
                "element": el,
                "selector": f"#{id_val}",
                "confidence": 0.92,
                "confidence_reason": "Stable ID still exists in current HTML.",
            })

    # Strategy 4: Same name attribute (form inputs)
    name_val = attrs.get("name", "")
    if isinstance(name_val, list):
        name_val = " ".join(name_val)
    name_val = name_val.strip()
    if name_val and tag in ("input", "select", "textarea", "button"):
        sel = f'{tag}[name="{name_val}"]'
        el = curr_soup.select_one(sel)
        if el:
            candidates.append({
                "element": el,
                "selector": sel,
                "confidence": 0.90,
                "confidence_reason": "Name attribute unchanged and selector matched current HTML.",
            })

    # Strategy 5: Same tag + text content (for buttons/links)
    if text and tag in ("button", "a", "label", "h1", "h2", "h3", "th"):
        matches = curr_soup.find_all(tag)
        for m in matches:
            m_text = m.get_text(strip=True)[:100]
            if m_text.lower() == text.lower():
                # Build a selector for this element
                m_id = m.attrs.get("id", "")
                if isinstance(m_id, list):
                    m_id = " ".join(m_id)
                m_id = m_id.strip()
                m_testid = m.attrs.get("data-testid", "")
                if isinstance(m_testid, list):
                    m_testid = " ".join(m_testid)
                m_testid = m_testid.strip()

                if m_testid:
                    sel = f'[data-testid="{m_testid}"]'
                elif m_id and not _is_dynamic_id(m_id):
                    sel = f"#{m_id}"
                else:
                    sem_cls = _best_semantic_class(m.name, m.attrs or {})
                    if sem_cls:
                        sel = f"{tag}.{sem_cls}"
                    else:
                        sel = tag
                candidates.append({
                    "element": m,
                    "selector": sel,
                    "confidence": 0.75,
                    "confidence_reason": "Visible text and tag matched in current HTML.",
                })
                break

    # Strategy 6: Same tag + type attribute (input types)
    type_val = attrs.get("type", "")
    if isinstance(type_val, list):
        type_val = " ".join(type_val)
    type_val = type_val.strip()
    if type_val and tag == "input":
        role_sel = f'input[type="{type_val}"]'
        el = curr_soup.select_one(role_sel)
        if el:
            candidates.append({
                "element": el,
                "selector": role_sel,
                "confidence": 0.60,
                "confidence_reason": "Input type matched in current HTML.",
            })

    # Strategy 7: Fuzzy ID match — IDs sharing significant word parts
    if id_val and not _is_dynamic_id(id_val) and len(id_val) >= 3:
        id_parts = set(re.split(r'[-_]', id_val.lower()))
        id_parts.discard("")
        if id_parts:
            for el in curr_soup.find_all(tag):
                curr_id = _attr_val(el.attrs.get("id", ""))
                if not curr_id or curr_id == id_val or _is_dynamic_id(curr_id):
                    continue
                curr_parts = set(re.split(r'[-_]', curr_id.lower()))
                curr_parts.discard("")
                overlap = id_parts & curr_parts
                if overlap and len(overlap) >= max(1, min(len(id_parts), len(curr_parts)) - 1):
                    sel = f"#{curr_id}"
                    if not any(c["selector"] == sel for c in candidates):
                        candidates.append({
                            "element": el,
                            "selector": sel,
                            "confidence": 0.70,
                            "confidence_reason": f"Similar ID (shared parts: {', '.join(sorted(overlap))}).",
                        })
                        break

    # Strategy 8: Same data-testid/data-cy attribute with similar value (prefix/suffix match)
    for s8_attr in ("data-testid", "data-cy", "data-test"):
        s8_val = _attr_val(attrs.get(s8_attr, ""))
        if not s8_val or len(s8_val) < 2:
            continue
        if any(c.get("confidence", 0) >= 0.90 for c in candidates):
            break
        for el in curr_soup.find_all(True, {s8_attr: True}):
            curr_val = _attr_val(el.attrs.get(s8_attr, ""))
            if curr_val == s8_val or not curr_val:
                continue
            if (curr_val.lower().startswith(s8_val.lower())
                    or s8_val.lower().startswith(curr_val.lower())):
                sel = f'[{s8_attr}="{curr_val}"]'
                if not any(c["selector"] == sel for c in candidates):
                    candidates.append({
                        "element": el,
                        "selector": sel,
                        "confidence": 0.72,
                        "confidence_reason": f"Similar {s8_attr} value ('{s8_val}' → '{curr_val}').",
                    })
                    break

    # Strategy 9: Structural position — same tag at same sibling index in identifiable parent
    if not candidates:
        from bs4 import Tag as _Tag
        parent = prev_el.parent
        if isinstance(parent, _Tag) and parent.name not in ("html", "[document]"):
            siblings = [c for c in parent.children if isinstance(c, _Tag)]
            try:
                idx = siblings.index(prev_el)
            except ValueError:
                idx = -1
            if idx >= 0:
                curr_parents = []
                p_id = _attr_val(parent.attrs.get("id", ""))
                p_testid = _attr_val(parent.attrs.get("data-testid", ""))
                if p_id and not _is_dynamic_id(p_id):
                    p = curr_soup.find(id=p_id)
                    if p:
                        curr_parents.append(p)
                if p_testid:
                    p = curr_soup.select_one(f'[data-testid="{p_testid}"]')
                    if p and p not in curr_parents:
                        curr_parents.append(p)
                if not curr_parents and parent.name == "body":
                    p = curr_soup.find("body")
                    if p:
                        curr_parents.append(p)
                for cp in curr_parents:
                    cp_siblings = [c for c in cp.children if isinstance(c, _Tag)]
                    if idx < len(cp_siblings) and cp_siblings[idx].name == tag:
                        m = cp_siblings[idx]
                        m_testid = _attr_val(m.attrs.get("data-testid", ""))
                        m_id = _attr_val(m.attrs.get("id", ""))
                        if m_testid:
                            sel = f'[data-testid="{m_testid}"]'
                        elif m_id and not _is_dynamic_id(m_id):
                            sel = f"#{m_id}"
                        else:
                            continue
                        if not any(c["selector"] == sel for c in candidates):
                            candidates.append({
                                "element": m,
                                "selector": sel,
                                "confidence": 0.68,
                                "confidence_reason": "Same tag at same structural position in parent.",
                            })
                            break

    # Strategy 10: Structural position match for class-based selectors
    # When element has a semantic class but no id/testid/aria, find the same-tag
    # element at the same sibling index and build a selector from its new class.
    if not candidates:
        from bs4 import Tag as _Tag2
        parent = prev_el.parent
        if isinstance(parent, _Tag2) and parent.name not in ("html", "[document]"):
            siblings = [c for c in parent.children if isinstance(c, _Tag2)]
            try:
                idx = siblings.index(prev_el)
            except ValueError:
                idx = -1
            if idx >= 0:
                # Try to find the equivalent parent in current HTML via any stable attr
                curr_parents = _find_curr_parents(parent, curr_soup)
                for cp in curr_parents:
                    cp_siblings = [c for c in cp.children if isinstance(c, _Tag2)]
                    if idx < len(cp_siblings) and cp_siblings[idx].name == tag:
                        m = cp_siblings[idx]
                        m_cls = _best_semantic_class(m.name, m.attrs or {})
                        m_testid = _attr_val((m.attrs or {}).get("data-testid", ""))
                        m_id = _attr_val((m.attrs or {}).get("id", ""))
                        if m_testid:
                            sel = f'[data-testid="{m_testid}"]'
                            conf = 0.75
                        elif m_id and not _is_dynamic_id(m_id):
                            sel = f"#{m_id}"
                            conf = 0.72
                        elif m_cls:
                            sel = f"{tag}.{m_cls}"
                            conf = 0.65
                        else:
                            continue
                        candidates.append({
                            "element": m,
                            "selector": sel,
                            "confidence": conf,
                            "confidence_reason": "Same tag at same structural position (class-level match).",
                        })
                        break

    if not candidates:
        return None

    # Return highest-confidence candidate
    return max(candidates, key=lambda c: c["confidence"])


def _find_curr_parents(prev_parent, curr_soup) -> list:
    """Find the equivalent parent element in curr_soup via any stable attribute."""
    from bs4 import Tag as _Tag3
    curr_parents = []
    attrs = prev_parent.attrs or {}
    p_id = _attr_val(attrs.get("id", ""))
    p_testid = _attr_val(attrs.get("data-testid", ""))
    p_cls = _best_semantic_class(prev_parent.name, attrs)

    if p_id and not _is_dynamic_id(p_id):
        p = curr_soup.find(id=p_id)
        if p:
            curr_parents.append(p)
    if p_testid:
        p = curr_soup.select_one(f'[data-testid="{p_testid}"]')
        if p and p not in curr_parents:
            curr_parents.append(p)
    if p_cls and not curr_parents:
        matches = curr_soup.select(f"{prev_parent.name}.{p_cls}")
        if len(matches) == 1:
            curr_parents.append(matches[0])
    # If parent itself was renamed, try to find it by walking up
    if not curr_parents and isinstance(prev_parent.parent, _Tag3):
        grandparents = _find_curr_parents(prev_parent.parent, curr_soup)
        gp_siblings_tag = prev_parent.name
        pp_siblings = [c for c in prev_parent.parent.children if isinstance(c, _Tag3)]
        try:
            pp_idx = pp_siblings.index(prev_parent)
        except ValueError:
            pp_idx = -1
        if pp_idx >= 0:
            for gp in grandparents:
                gp_children = [c for c in gp.children if isinstance(c, _Tag3)]
                if pp_idx < len(gp_children) and gp_children[pp_idx].name == gp_siblings_tag:
                    curr_parents.append(gp_children[pp_idx])
                    break
    if not curr_parents and prev_parent.name == "body":
        p = curr_soup.find("body")
        if p:
            curr_parents.append(p)
    return curr_parents


def _attr_val(val) -> str:
    """Normalize an attribute value to a stripped string."""
    if isinstance(val, list):
        val = " ".join(val)
    return str(val).strip()


def _is_dynamic_id(id_val: str) -> bool:
    return bool(
        re.search(r'\d{4,}', id_val)
        or re.search(r'[0-9a-f]{6,}', id_val, re.I)
        or re.search(r'__[A-Z0-9]{4,}', id_val)
        or len(id_val) > 32
    )


# ─────────────────────────────────────────────────────────────────────────────
# Auto-discovery
# ─────────────────────────────────────────────────────────────────────────────

def _auto_discover(prev_soup, curr_soup, existing_selectors: set) -> list[dict]:
    """
    Extract important elements from prev_soup that aren't covered by
    explicit selectors. Check each one against curr_soup.
    """
    from bs4 import Tag

    discovered: list[dict] = []
    seen_selectors: set = set(existing_selectors)

    for el in prev_soup.find_all(True):
        if not isinstance(el, Tag):
            continue
        tag = (el.name or "").lower()
        attrs = el.attrs or {}
        if (
            tag not in _INTERACTIVE_TAGS
            and tag not in _CONTENT_TAGS
            and not _has_stable_selector_attr(tag, attrs)
        ):
            continue

        # Build the most stable selector for this element
        sel, name = _build_stable_selector(el, tag, attrs)
        if not sel or sel in seen_selectors:
            continue
        seen_selectors.add(sel)

        result = _check_selector(
            name=name,
            selector=sel,
            sel_type="css",
            prev_soup=prev_soup,
            curr_soup=curr_soup,
            source="auto_discovered",
        )
        # Only include broken ones in auto-discovery output (reduce noise)
        if result["is_broken"]:
            discovered.append(result)

    return discovered


def _has_stable_selector_attr(tag: str, attrs: dict) -> bool:
    """True when a non-priority tag still has a selector worth checking."""
    for attr in ("data-testid", "data-cy", "data-test", "aria-label"):
        val = attrs.get(attr, "")
        if isinstance(val, list):
            val = " ".join(val)
        if str(val).strip():
            return True

    id_val = attrs.get("id", "")
    if isinstance(id_val, list):
        id_val = " ".join(id_val)
    id_val = str(id_val).strip()
    if id_val and not _is_dynamic_id(id_val) and len(id_val) < 40:
        return True

    name_val = attrs.get("name", "")
    if isinstance(name_val, list):
        name_val = " ".join(name_val)
    if str(name_val).strip() and tag in ("input", "select", "textarea", "button"):
        return True

    if _best_semantic_class(tag, attrs):
        return True

    return False


# Framework / auto-generated class prefixes that should never be used as selectors
_FRAMEWORK_CLASS_RE = re.compile(
    r"^(Mui|css-|sc-|jss|svelte-|vue-|tw-|go\d|react-|__)"
    r"|^[0-9a-f]{7,}$",
    re.IGNORECASE,
)

# Short utility classes that are too generic for reliable selectors
_UTILITY_CLASS_RE = re.compile(
    r"^(flex|grid|block|inline|hidden|relative|absolute|fixed|static"
    r"|jc-|al-|mb-|mt-|ml-|mr-|mx-|my-|px-|py-|pt-|pb-|pl-|pr-"
    r"|w-|h-|min-|max-|text-|font-|bg-|border-|rounded-|shadow-"
    r"|overflow-|cursor-|opacity-|z-|gap-|col-|row-|order-"
    r"|d-flex|d-block|d-none|d-inline"
    r"|items-|justify-|self-|place-|content-)",
    re.IGNORECASE,
)

# camelCase pattern (at least one lowercase-to-uppercase transition, 6+ chars)
_CAMEL_CASE_RE = re.compile(r"^[a-z]+[A-Z][a-zA-Z]{3,}$")


def _best_semantic_class(tag: str, attrs: dict) -> Optional[str]:
    """Return the best semantic (human-authored) class name for selector use, or None.

    Prefers longer, more specific class names over short utility classes.
    Accepts both kebab-case (course-list-count) and camelCase (dropWrapper).
    """
    classes = attrs.get("class", [])
    if isinstance(classes, str):
        classes = classes.split()

    candidates: list[tuple[int, str]] = []
    for cls in classes:
        if len(cls) < 5 or len(cls) > 40:
            continue
        if _FRAMEWORK_CLASS_RE.match(cls):
            continue
        if _UTILITY_CLASS_RE.match(cls):
            continue
        is_kebab = "-" in cls
        is_camel = bool(_CAMEL_CASE_RE.match(cls))
        if is_kebab or is_camel:
            candidates.append((len(cls), cls))

    if not candidates:
        return None
    # Prefer the longest (most specific) class name
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def _rank_auto_discovered(discovered: list[dict], current_html: str) -> list[dict]:
    """Rank discovered selectors with the existing ranker, falling back to confidence."""
    if len(discovered) <= _AUTO_DISCOVER_LIMIT:
        return discovered

    try:
        from bs4 import BeautifulSoup
        from src.ml.ranker import SelectorRanker

        curr_soup = BeautifulSoup(current_html, "lxml")
        candidates: list[dict] = []
        for item in discovered:
            candidate_selector = item.get("suggested_selector") or item["original_selector"]
            ranked_item = dict(item)
            ranked_item["selector"] = candidate_selector
            ranked_item["new_selector"] = candidate_selector
            ranked_item["match_count"] = _match_count(curr_soup, candidate_selector)
            candidates.append(ranked_item)
        return SelectorRanker().rank(candidates, current_html)
    except Exception as exc:
        logger.warning("[Compare] Auto-discovery ranking failed; using confidence order: %s", exc)
        return sorted(discovered, key=lambda item: item.get("confidence", 0.0), reverse=True)


def _match_count(soup, selector: str) -> int:
    try:
        return len(soup.select(selector)) if selector else 0
    except Exception:
        return 0


def _build_stable_selector(el, tag: str, attrs: dict) -> tuple[str, str]:
    """Build the most stable CSS selector for an element. Returns (selector, name)."""
    # Priority: data-testid > data-cy > aria-label > stable id > name attr > semantic class
    for attr in ("data-testid", "data-cy", "data-test"):
        val = attrs.get(attr, "")
        if isinstance(val, list):
            val = " ".join(val)
        val = val.strip()
        if val:
            return f'[{attr}="{val}"]', f"{tag}[{attr}={val}]"

    aria = attrs.get("aria-label", "")
    if isinstance(aria, list):
        aria = " ".join(aria)
    aria = aria.strip()
    if aria and len(aria) < 60:
        return f'[aria-label="{aria}"]', f"{tag}[aria-label={aria}]"

    id_val = attrs.get("id", "")
    if isinstance(id_val, list):
        id_val = " ".join(id_val)
    id_val = id_val.strip()
    if id_val and not _is_dynamic_id(id_val) and len(id_val) < 40:
        return f"#{id_val}", f"{tag}#{id_val}"

    name_val = attrs.get("name", "")
    if isinstance(name_val, list):
        name_val = " ".join(name_val)
    name_val = name_val.strip()
    if name_val and tag in ("input", "select", "textarea", "button"):
        return f'{tag}[name="{name_val}"]', f"{tag}[name={name_val}]"

    # Semantic class: use unique, meaningful class names on interactive/content elements
    cls_best = _best_semantic_class(tag, attrs)
    if cls_best:
        return f"{tag}.{cls_best}", f"{tag}.{cls_best}"

    return "", ""


# ─────────────────────────────────────────────────────────────────────────────
# Structural diff
# ─────────────────────────────────────────────────────────────────────────────

def _suggested_code_from_previous(result: dict) -> Optional[str]:
    """
    Build suggested_code from the previous element and only apply selector attrs.
    This avoids copying unrelated DOM/content changes from the current page.
    """
    suggested_selector = result.get("suggested_selector")
    previous_code = result.get("previous_working_code") or result.get("previous_element_html")
    if not suggested_selector or not previous_code:
        return None

    selector_attrs = _selector_attrs_from_css(suggested_selector)
    if not selector_attrs:
        return previous_code

    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(previous_code, "lxml")
        element = _first_content_element(soup)
        if element is None:
            return previous_code

        for attr, value in selector_attrs.items():
            if attr == "class":
                existing = element.attrs.get("class", [])
                if isinstance(existing, str):
                    existing = existing.split()
                merged = list(dict.fromkeys([*existing, *value]))
                element.attrs[attr] = merged
            else:
                element.attrs[attr] = value
        return str(element)
    except Exception as exc:
        logger.warning("[Compare] suggested_code generation failed for %s: %s", result.get("original_selector"), exc)
        return previous_code


def _selector_attrs_from_css(selector: str) -> dict[str, object]:
    attrs: dict[str, object] = {}

    id_match = re.search(r"#([A-Za-z_][\w\-:.]*)", selector)
    if id_match:
        attrs["id"] = id_match.group(1)

    classes = re.findall(r"\.([A-Za-z_][\w-]*)", selector)
    if classes:
        attrs["class"] = classes

    attr_pattern = re.compile(
        r"\[\s*([A-Za-z_:][\w:.-]*)\s*(?:[*^$|~]?=\s*([\"']?)(.*?)\2)?\s*\]"
    )
    for attr, _quote, value in attr_pattern.findall(selector):
        attr = attr.strip()
        if attr in _SELECTOR_PATCH_ATTRS:
            if value:
                attrs[attr] = value

    return attrs


def _first_content_element(soup):
    from bs4 import Tag

    body = soup.find("body")
    if isinstance(body, Tag):
        direct = [child for child in body.children if isinstance(child, Tag)]
        if direct:
            return direct[0]
        nested = body.find(True)
        if isinstance(nested, Tag):
            return nested

    for element in soup.find_all(True):
        if isinstance(element, Tag) and element.name not in {"html", "body"}:
            return element
    return None


def _structural_diff(prev_soup, curr_soup) -> str:
    """Produce a short textual summary of structural changes between two DOMs."""
    from bs4 import Tag

    def _collect(soup) -> dict:
        ids: set = set()
        testids: set = set()
        tags: dict = {}
        for el in soup.find_all(True):
            if not isinstance(el, Tag):
                continue
            tag = el.name or ""
            tags[tag] = tags.get(tag, 0) + 1
            id_val = el.attrs.get("id", "")
            if isinstance(id_val, list):
                id_val = " ".join(id_val)
            id_val = id_val.strip()
            if id_val and not _is_dynamic_id(id_val):
                ids.add(id_val)
            for attr in ("data-testid", "data-cy"):
                v = el.attrs.get(attr, "")
                if isinstance(v, list):
                    v = " ".join(v)
                v = v.strip()
                if v:
                    testids.add(f"{attr}={v}")
        return {"ids": ids, "testids": testids, "tags": tags}

    prev = _collect(prev_soup)
    curr = _collect(curr_soup)

    removed_ids    = prev["ids"]    - curr["ids"]
    added_ids      = curr["ids"]    - prev["ids"]
    removed_testid = prev["testids"] - curr["testids"]
    added_testid   = curr["testids"] - prev["testids"]

    lines: list[str] = []

    if removed_ids:
        lines.append(f"Removed IDs: {', '.join(sorted(removed_ids)[:10])}")
    if added_ids:
        lines.append(f"Added IDs: {', '.join(sorted(added_ids)[:10])}")
    if removed_testid:
        lines.append(f"Removed test attributes: {', '.join(sorted(removed_testid)[:10])}")
    if added_testid:
        lines.append(f"Added test attributes: {', '.join(sorted(added_testid)[:10])}")

    # Tag count changes
    for tag in ("input", "button", "a", "form", "select"):
        p = prev["tags"].get(tag, 0)
        c = curr["tags"].get(tag, 0)
        if p != c:
            change = f"+{c-p}" if c > p else str(c - p)
            lines.append(f"<{tag}> count: {p} → {c} ({change})")

    if not lines:
        return "No significant structural changes detected in IDs or interactive elements."

    return " | ".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# LLM analysis
# ─────────────────────────────────────────────────────────────────────────────

_LLM_CHUNK_SIZE = 20  # max broken selectors per LLM call (keeps prompt under token limit)


async def _llm_analyze(
    broken_results: list[dict],
    prev_html: str,
    curr_html: str,
    url: Optional[str],
    framework: Optional[str],
) -> str:
    """
    LLM reads BOTH full HTML structures independently and produces:
      - per-selector root cause + best fix
      - test_diagnostic: actionable code-level fix instructions
      - overall summary

    Processes ALL broken selectors in chunks of _LLM_CHUNK_SIZE so the
    prompt stays inside the token budget regardless of how many selectors
    are broken. Results are merged back into broken_results in-place.
    """
    from src.llm import get_llm_provider
    from src.llm.parser import LLMParser

    provider = get_llm_provider()

    prev_snippet = _extract_structural_context(prev_html, _MAX_HTML_FOR_LLM)
    curr_snippet = _extract_structural_context(curr_html, _MAX_HTML_FOR_LLM)

    fw_line  = f"Framework: {framework}" if framework else ""
    url_line = f"Page URL: {url}" if url else ""
    context_header = "  ".join(filter(None, [fw_line, url_line]))

    summary_parts: list[str] = []
    total = len(broken_results)
    logger.info("[Compare/LLM] Processing %d broken selectors in chunks of %d", total, _LLM_CHUNK_SIZE)

    for chunk_start in range(0, total, _LLM_CHUNK_SIZE):
        chunk = broken_results[chunk_start:chunk_start + _LLM_CHUNK_SIZE]
        chunk_end = chunk_start + len(chunk)
        logger.info(
            "[Compare/LLM] Chunk %d-%d of %d",
            chunk_start + 1, chunk_end, total,
        )

        broken_lines: list[str] = []
        for r in chunk:
            lines = [f'SELECTOR: "{r["original_selector"]}"']
            if r.get("name"):
                lines[0] += f'  (label: {r["name"]})'
            if r.get("previous_element_html"):
                lines.append(f'  FOUND IN PREVIOUS HTML: {r["previous_element_html"][:400]}')
            if r.get("current_best_match_html"):
                lines.append(f'  ENGINE HINT (unverified): {r["current_best_match_html"][:300]}')
                lines.append(
                    f'  ENGINE HINT SELECTOR: {r.get("suggested_selector","?")} '
                    f'(conf {r.get("confidence",0):.0%})'
                )
            else:
                lines.append('  ENGINE: element not found in current DOM — may be removed or restructured')
            broken_lines.append("\n".join(lines))

        prompt = f"""You are a senior QA automation engineer performing a test-healing analysis.
{context_header}

Your job is to independently analyze why each broken selector stopped working, by reading both HTML pages in full.
Do NOT blindly accept the engine hints — verify against the CURRENT HTML yourself and choose the best fix.

━━━ BROKEN SELECTORS TO HEAL (batch {chunk_start + 1}–{chunk_end} of {total}) ━━━
{chr(10).join(f"[{i+1}] {bl}" for i, bl in enumerate(broken_lines))}

━━━ PREVIOUS HTML — working state (noise-cleaned: scripts/styles removed, DOM preserved) ━━━
```html
{prev_snippet}
```

━━━ CURRENT HTML — broken state (noise-cleaned) ━━━
```html
{curr_snippet}
```

━━━ INSTRUCTIONS ━━━
For EACH broken selector above:

STEP 1 — Find in PREVIOUS HTML: Locate the exact element. Copy its full HTML.
STEP 2 — Find in CURRENT HTML: Where did it go? (renamed / restructured / removed / moved)
STEP 3 — Choose BEST replacement selector priority:
  1. data-testid  2. data-cy/data-test  3. aria-label  4. stable id
  5. name attr (inputs)  6. tag+text (buttons/headings)  7. tag+type (fallback)
  If removed entirely → null.
STEP 4 — Write test_diagnostic: (1) what it targeted, (2) why broke, (3) exact fix, (4) stability note.

Respond ONLY with this exact JSON (no markdown, no prose outside JSON):
{{
  "summary": "2-3 sentences: what structurally changed and why selectors broke",
  "broken_selectors": [
    {{
      "original_selector": "<exact string>",
      "previous_working_code": "<full HTML from PREVIOUS>",
      "current_broken_code": "<full HTML in CURRENT, or REMOVED>",
      "suggested_selector": "<best CSS selector or null>",
      "suggested_code": "<full HTML of target element in current page, or null>",
      "root_cause": "<id renamed|class changed|element moved|element removed|restructured>",
      "fix_explanation": "<one sentence>",
      "test_diagnostic": "<3-5 sentence paragraph>",
      "confidence": 0.95
    }}
  ]
}}"""

        try:
            raw = await provider.generate_completion(prompt, temperature=0.1)
            parsed = LLMParser.extract_json(raw)
        except Exception as exc:
            logger.warning("[Compare/LLM] Chunk %d-%d failed: %s", chunk_start + 1, chunk_end, exc)
            continue

        if not parsed:
            logger.warning("[Compare/LLM] Chunk %d-%d returned unparseable response", chunk_start + 1, chunk_end)
            continue

        llm_map = {
            r["original_selector"]: r
            for r in (parsed.get("broken_selectors") or [])
        }
        for result in chunk:
            sel = result["original_selector"]
            llm_r = llm_map.get(sel)
            if not llm_r:
                continue

            if llm_r.get("previous_working_code"):
                result["previous_working_code"] = llm_r["previous_working_code"]
            if llm_r.get("current_broken_code"):
                result["current_broken_code"] = llm_r["current_broken_code"]
            if llm_r.get("suggested_code"):
                result["suggested_code"] = llm_r["suggested_code"]

            llm_conf = float(llm_r.get("confidence", 0))
            llm_sel  = llm_r.get("suggested_selector") or None
            if llm_sel and llm_conf >= result.get("confidence", 0):
                result["suggested_selector"] = llm_sel
                result["confidence"] = llm_conf

            if llm_r.get("fix_explanation"):
                result["reason"] = llm_r["fix_explanation"]
            if llm_r.get("root_cause"):
                result["root_cause"] = llm_r["root_cause"]
            if llm_r.get("test_diagnostic"):
                result["test_diagnostic"] = llm_r["test_diagnostic"]

        chunk_summary = parsed.get("summary", "")
        if chunk_summary:
            summary_parts.append(chunk_summary)

    if summary_parts:
        return " | ".join(summary_parts)
    return _fallback_summary(broken_results)


def _extract_structural_context(html: str, max_chars: int) -> str:
    """
    Build a focused structural skeleton of the page for LLM context.

    Instead of blindly taking the first N chars (which misses content
    deep in large pages), this extracts the elements that matter most
    for selector analysis:

    Priority 1 — Page landmarks:  <header>, <nav>, <main>, <footer>
    Priority 2 — Every <form> with its complete contents
    Priority 3 — Every element that has data-testid / data-cy / aria-label / stable id
    Priority 4 — All headings (h1-h3) — give the LLM structural orientation
    Priority 5 — All interactive elements (input/button/select/a) not already included

    Sections are deduped and concatenated up to max_chars.
    Falls back to first-N-chars if parsing fails.
    """
    from bs4 import BeautifulSoup, Tag

    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        return html[:max_chars]

    seen_ids: set[int] = set()   # track element object ids to avoid duplicates
    sections: list[str] = []

    def _add(el: Tag, limit: int = 2000) -> None:
        eid = id(el)
        if eid in seen_ids:
            return
        seen_ids.add(eid)
        sections.append(str(el)[:limit])

    # 1. Structural landmarks — the LLM needs page orientation
    for landmark in ("header", "nav", "main", "footer", "aside", "section", "article"):
        for el in soup.find_all(landmark)[:5]:
            if isinstance(el, Tag):
                _add(el, limit=5000)

    # 2. Every form with ALL its contents — forms are the highest-value targets
    for el in soup.find_all("form"):
        if isinstance(el, Tag):
            _add(el, limit=5000)

    # 3. ALL elements with stable test / ARIA / id attributes (no cap)
    for el in soup.find_all(True):
        if not isinstance(el, Tag):
            continue
        attrs = el.attrs or {}
        has_testid    = bool(attrs.get("data-testid") or attrs.get("data-cy") or attrs.get("data-test"))
        has_aria      = bool(attrs.get("aria-label") or attrs.get("aria-labelledby") or attrs.get("aria-describedby"))
        has_role      = bool(attrs.get("role") in ("button", "textbox", "checkbox", "radio", "link", "navigation", "main", "form", "dialog"))
        id_val        = str(attrs.get("id", "") or "")
        has_stable_id = bool(id_val and not _is_hash_class(id_val) and len(id_val) < 60)
        if has_testid or has_aria or has_role or has_stable_id:
            _add(el, limit=800)

    # 4. All headings — structural orientation
    for el in soup.find_all(["h1", "h2", "h3", "h4"]):
        if isinstance(el, Tag):
            _add(el, limit=300)

    # 5. ALL interactive elements — no artificial cap (LLM needs to see every button/input)
    for el in soup.find_all(["input", "button", "select", "textarea"]):
        if isinstance(el, Tag):
            _add(el, limit=600)

    # 6. Links with meaningful href or text
    for el in soup.find_all("a"):
        if not isinstance(el, Tag):
            continue
        attrs = el.attrs or {}
        href = str(attrs.get("href", "") or "")
        text = el.get_text(strip=True)[:80]
        # Skip pure-JS and empty anchors — they add noise
        if href and href not in ("#", "javascript:void(0)", "") or text:
            _add(el, limit=400)

    combined = "\n".join(sections)

    # If the structural extraction came up nearly empty, fall back to body text
    if len(combined) < 200:
        body = soup.find("body")
        combined = str(body)[:max_chars] if body else html[:max_chars]

    return combined[:max_chars]


def _fallback_summary(broken: list[dict]) -> str:
    """Summary when LLM unavailable."""
    count = len(broken)
    selectors = ", ".join(f'"{r["original_selector"]}"' for r in broken[:5])
    return (
        f"{count} selector(s) broke after HTML change: {selectors}. "
        "Elements were not found at their expected locations. "
        "Check if IDs/classes were renamed or if elements were restructured."
    )


# ─────────────────────────────────────────────────────────────────────────────
# HTML normalization helper — targeted noise removal only
# ─────────────────────────────────────────────────────────────────────────────

# Only remove tags that are 100% noise for selector analysis.
# Do NOT add iframe/slot/template here without careful thought — they can
# contain real test targets in SPAs.
_NOISE_TAGS = frozenset({
    "script", "style", "noscript", "meta", "link", "base",
    "amp-analytics", "amp-pixel",
})

# Precise regex for provably auto-generated CSS class / id tokens.
# Targets framework output only — NOT BEM or utility names.
#
# Matches:
#   css-3kL9x        → emotion / MUI  (css- prefix + alphanumeric hash)
#   sc-hKgILt        → styled-components  (sc- prefix + hash)
#   jss123           → JSS  (jss prefix + digits)
#   abcdef01         → pure lowercase hex 7+ chars
#   ABCDEF01         → pure uppercase hex 7+ chars
#
# Does NOT match:
#   flex, flex-col, jc-bw, mb-36   → utility classes
#   MuiButton-root                  → framework component name (PascalCase start)
#   textfield-v2--input             → BEM double-dash  (English words only)
#   btn-continue, form_action_submit → semantic names
#   start-login                     → plain kebab-case
_HASH_CLASS_RE = re.compile(
    r"^(css|sc|jss|svelte|vue|tw)-[a-zA-Z0-9]{4,}$"  # framework-prefix + hash
    r"|^[0-9a-f]{7,}$",                                # pure hex hash (7+ chars)
    re.IGNORECASE,
)


def _is_hash_class(val: str) -> bool:
    """True only when a class/id token is provably auto-generated."""
    if len(val) > 60:
        return True
    return bool(_HASH_CLASS_RE.match(val))


def _normalize(html: str) -> str:
    """
    Minimal HTML cleaning for LLM context.

    What is removed (definite noise only):
    - <script>, <style>, <noscript>, <meta>, <link>, <base>, <amp-*> tags
    - SVG <defs> and <symbol> blocks (icon sprite libraries)
    - HTML comments
    - 1×1 tracking pixel images
    - Auto-generated CSS-in-JS class tokens (css-xxx, sc-xxx, pure hex)

    What is ALWAYS preserved:
    - Every element in the DOM including display:none ones
      (the raw HTML is used for selector matching; the cleaned version is
       only for LLM context — we want the LLM to see the full structure)
    - All interactive elements: input, button, form, select, textarea, a, label
    - All semantic names, BEM classes, utility classes (flex, btn-primary, etc.)
    - All stable attributes: id, name, data-testid, aria-*, role, placeholder

    Falls back to regex-only strip when BeautifulSoup is unavailable.
    """
    from bs4 import BeautifulSoup, Tag, Comment

    if not html or not html.strip():
        return ""

    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        # Hard fallback: regex-strip scripts/styles only
        cleaned = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", "",
                         html, flags=re.DOTALL | re.I)
        return cleaned[:_MAX_HTML_FOR_LLM]

    # ── 1. Remove definite-noise tags ────────────────────────────────────────
    for tag_name in _NOISE_TAGS:
        for node in soup.find_all(tag_name):
            node.decompose()

    # ── 2. Remove SVG sprite definitions (icon libraries, not meaningful) ────
    for node in soup.find_all("defs"):
        node.decompose()
    for node in soup.find_all("symbol"):
        node.decompose()

    # ── 3. Remove HTML comments ──────────────────────────────────────────────
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        comment.extract()

    # ── 4. Remove tracking pixels (1×1 or 0×0 images) ───────────────────────
    for img in soup.find_all("img"):
        attrs = img.attrs or {}
        w = str(attrs.get("width", "")).strip()
        h = str(attrs.get("height", "")).strip()
        if w in ("0", "1") and h in ("0", "1"):
            img.decompose()

    # ── 5. Strip only provably auto-generated class tokens ───────────────────
    #  Keep the element itself — only remove the hash class names.
    for tag in soup.find_all(True):
        if not isinstance(tag, Tag):
            continue
        attrs = tag.attrs or {}
        if "class" in attrs:
            classes = attrs["class"]
            if isinstance(classes, str):
                classes = classes.split()
            stable = [c for c in classes if not _is_hash_class(c)]
            if stable:
                tag.attrs["class"] = stable
            else:
                del tag.attrs["class"]

    # ── 6. Compress whitespace only ──────────────────────────────────────────
    body = soup.find("body")
    cleaned = str(body) if body else str(soup)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)   # collapse horizontal space
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)    # max 2 blank lines
    cleaned = cleaned.strip()

    # ── 7. Safety: if cleaning went too far, fall back to raw minus scripts ──
    if len(cleaned) < 200 and len(html) > 1000:
        logger.warning(
            "[compare/_normalize] Cleaned HTML too short (%d chars) for %d char input"
            " — using regex fallback",
            len(cleaned), len(html),
        )
        cleaned = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", "",
                         html, flags=re.DOTALL | re.I)
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)

    return cleaned
