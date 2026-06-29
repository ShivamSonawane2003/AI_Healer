"""
Agent 1 — Investigator

Pure BeautifulSoup DOM analysis. No LLM calls.

For each broken selector, extracts a focused context package:
  - The exact element from previous HTML (what was targeted)
  - Parent chain (3 levels: structural orientation)
  - Form ancestor HTML (if the element sits inside a form)
  - Sibling elements (what's nearby in the same container)
  - Candidate elements in current HTML (same stable attrs, same text, same type)
  - DOM observations (structured summary of what was found)

This gives HealerAgent a tight 2-3K context per selector instead of
requiring it to scan 80K chars of full page HTML.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from src.agents.base import BaseAgent
from src.services.compare_service import _best_semantic_class

logger = logging.getLogger(__name__)


class InvestigatorAgent(BaseAgent):
    """Extracts per-selector DOM context from both HTML pages. No LLM calls."""

    async def run(
        self,
        broken_results: list[dict],
        prev_html: str,
        curr_html: str,
    ) -> dict:
        """
        Input:
          broken_results: broken selector dicts from compare_service
          prev_html: normalized previous HTML
          curr_html: normalized current HTML

        Output: {
          "selector_contexts": [ { per-selector context } ],
          "page_diff_observations": "...",
          "artifacts_dir": "...",
          "elapsed_s": ...,
        }
        """
        self.start_timer("investigator")
        self.save_artifact("01_investigator_input.json", {
            "broken_count": len(broken_results),
            "selectors": [r["original_selector"] for r in broken_results],
            "prev_html_len": len(prev_html),
            "curr_html_len": len(curr_html),
        })

        self.logger.info("[Investigator] Analyzing %d broken selectors", len(broken_results))

        from bs4 import BeautifulSoup

        prev_soup = BeautifulSoup(prev_html, "lxml")
        curr_soup = BeautifulSoup(curr_html, "lxml")

        selector_contexts: list[dict] = []
        for r in broken_results:
            ctx = self._build_context(r, prev_soup, curr_soup)
            selector_contexts.append(ctx)
            self.logger.info(
                "[Investigator] selector=%r prev_found=%s candidates=%d",
                r["original_selector"][:60],
                ctx["prev_element"] is not None,
                len(ctx["curr_candidates"]),
            )

        page_diff = self._page_diff(prev_soup, curr_soup)

        output = {
            "selector_contexts": selector_contexts,
            "page_diff_observations": page_diff,
            "artifacts_dir": str(self.artifacts_dir),
            "elapsed_s": round(self.elapsed("investigator"), 2),
        }
        self.save_artifact("01_investigator_output.json", output)
        self.logger.info(
            "[Investigator] Done. %d contexts in %.1fs",
            len(selector_contexts), self.elapsed("investigator"),
        )
        return output

    # ─────────────────────────────────────────────────────────────────────────

    def _build_context(self, broken_result: dict, prev_soup, curr_soup) -> dict:
        selector = broken_result["original_selector"]
        name = broken_result.get("name") or selector

        from bs4 import Tag

        prev_el = _css_select_one(prev_soup, selector)
        curr_el = _css_select_one(curr_soup, selector)  # should be None (confirmed broken)

        candidates = self._find_candidates(prev_el, curr_soup)

        # If no candidates found but engine hint exists, validate and add it
        engine_hint = broken_result.get("suggested_selector", "")
        if not candidates and engine_hint:
            hint_el = _css_select_one(curr_soup, engine_hint)
            if hint_el:
                from bs4 import Tag as _HTag
                candidates.append({
                    "selector": engine_hint,
                    "html": str(hint_el)[:500] if isinstance(hint_el, _HTag) else "",
                    "confidence": broken_result.get("confidence", 0.65),
                    "reason": "Engine rule-match (structural position/attribute analysis)",
                })
                self.logger.info(
                    "[Investigator] Added engine hint %r as candidate for %r",
                    engine_hint, selector,
                )

        observations = self._make_observations(
            selector=selector,
            prev_el=prev_el,
            curr_el=curr_el,
            candidates=candidates,
            engine_hint=engine_hint,
        )

        return {
            "original_selector": selector,
            "name": name,
            "prev_element": str(prev_el)[:1500] if isinstance(prev_el, Tag) else None,
            "prev_parent_chain": _parent_chain(prev_el, depth=3) if isinstance(prev_el, Tag) else "",
            "prev_form_context": _form_ancestor(prev_el) if isinstance(prev_el, Tag) else None,
            "prev_siblings": _siblings(prev_el) if isinstance(prev_el, Tag) else "",
            "curr_candidates": candidates[:5],
            "engine_hint_selector": broken_result.get("suggested_selector", ""),
            "engine_hint_html": (broken_result.get("current_best_match_html") or "")[:400],
            "dom_observations": observations,
        }

    def _find_candidates(self, prev_el, curr_soup) -> list[dict]:
        """
        Find elements in current HTML that could be the same semantic element.
        Returns list sorted by confidence desc.
        """
        from bs4 import Tag

        if not isinstance(prev_el, Tag):
            return []

        candidates: list[dict] = []
        attrs = prev_el.attrs or {}
        tag = prev_el.name or "div"

        # Stable test attributes
        for attr in ("data-testid", "data-cy", "data-test"):
            val = _attr_str(attrs.get(attr, ""))
            if not val:
                continue
            sel = f'[{attr}="{val}"]'
            el = curr_soup.select_one(sel)
            if el:
                candidates.append({
                    "selector": sel, "html": str(el)[:500],
                    "confidence": 0.97, "reason": f"Same {attr}",
                })

        # aria-label
        aria = _attr_str(attrs.get("aria-label", ""))
        if aria:
            sel = f'[aria-label="{aria}"]'
            el = curr_soup.select_one(sel)
            if el:
                candidates.append({
                    "selector": sel, "html": str(el)[:500],
                    "confidence": 0.95, "reason": "Same aria-label",
                })

        # role attribute — reliable for ARIA landmarks (search, navigation, main…)
        # Only add when exactly one element in current HTML has that role (unambiguous)
        role_val = _attr_str(attrs.get("role", ""))
        if role_val and role_val not in ("presentation", "none"):
            role_matches = curr_soup.select(f'[role="{role_val}"]')
            if len(role_matches) == 1:
                m = role_matches[0]
                m_id = _attr_str(m.attrs.get("id", ""))
                sel = f"#{m_id}" if m_id and not _is_dynamic_id(m_id) else f'[role="{role_val}"]'
                candidates.append({
                    "selector": sel, "html": str(m)[:500],
                    "confidence": 0.82, "reason": f"Unique element with role={role_val}",
                })

        # Stable id
        id_val = _attr_str(attrs.get("id", ""))
        if id_val and not _is_dynamic_id(id_val):
            el = curr_soup.find(id=id_val)
            if el:
                candidates.append({
                    "selector": f"#{id_val}", "html": str(el)[:500],
                    "confidence": 0.92, "reason": "Same stable id",
                })

        # name attr on form elements
        name_val = _attr_str(attrs.get("name", ""))
        if name_val and tag in ("input", "select", "textarea", "button"):
            sel = f'{tag}[name="{name_val}"]'
            el = curr_soup.select_one(sel)
            if el:
                candidates.append({
                    "selector": sel, "html": str(el)[:500],
                    "confidence": 0.88, "reason": "Same name on form element",
                })

        # Cross-attribute migration: if prev has id="X", check [data-testid="X"] in curr.
        # Very common pattern when apps migrate from id-based to testid-based selectors.
        if id_val and not _is_dynamic_id(id_val):
            for testid_attr in ("data-testid", "data-cy", "data-test"):
                el = curr_soup.select_one(f'[{testid_attr}="{id_val}"]')
                if el and not any(c["html"][:50] == str(el)[:50] for c in candidates):
                    candidates.append({
                        "selector": f'[{testid_attr}="{id_val}"]',
                        "html": str(el)[:500],
                        "confidence": 0.85,
                        "reason": f"id '{id_val}' migrated to {testid_attr}",
                    })

        # Same tag + visible text (buttons, headings, labels, nav list items)
        text = prev_el.get_text(strip=True)[:80]
        if text and tag in ("button", "a", "label", "h1", "h2", "h3", "h4", "th", "li"):
            # For li elements, collect up to 2 text matches so the LLM can distinguish
            # between duplicate-text items (e.g. two "Create account" nav links).
            orig_child_classes: set[str] = {
                c for child in prev_el.find_all(True)
                for c in (child.attrs.get("class") or [])
            }
            li_collected = 0
            max_li = 2 if tag == "li" else 1
            for m in curr_soup.find_all(tag):
                if m.get_text(strip=True)[:80].lower() == text.lower():
                    m_attrs = m.attrs or {}
                    m_testid = _attr_str(m_attrs.get("data-testid", ""))
                    m_id = _attr_str(m_attrs.get("id", ""))
                    if m_testid:
                        sel = f'[data-testid="{m_testid}"]'
                    elif m_id and not _is_dynamic_id(m_id):
                        sel = f"#{m_id}"
                    else:
                        m_sem_cls = _best_semantic_class(m.name, m_attrs)
                        sel = f"{tag}.{m_sem_cls}" if m_sem_cls else tag
                    # Boost confidence for candidates whose child classes overlap the original.
                    # This disambiguates duplicate-text li items (e.g. icon vs no-icon variant).
                    if orig_child_classes:
                        m_html = str(m)
                        overlap = sum(1 for c in orig_child_classes if c in m_html)
                        conf = 0.75 + min(0.15, 0.03 * overlap)
                    else:
                        conf = 0.75
                    candidates.append({
                        "selector": sel, "html": str(m)[:500],
                        "confidence": conf, "reason": f"Same {tag} text: '{text[:30]}'",
                    })
                    li_collected += 1
                    if li_collected >= max_li:
                        break

        # Same type attribute — extended to button, not just input
        type_val = _attr_str(attrs.get("type", ""))
        if type_val and tag in ("input", "button"):
            sel = f'{tag}[type="{type_val}"]'
            el = curr_soup.select_one(sel)
            if el and not any(c["html"][:50] == str(el)[:50] for c in candidates):
                # Prefer the candidate that has a testid or aria-label
                el_attrs = el.attrs or {}
                el_testid = _attr_str(el_attrs.get("data-testid", ""))
                if el_testid:
                    sel = f'[data-testid="{el_testid}"]'
                candidates.append({
                    "selector": sel, "html": str(el)[:500],
                    "confidence": 0.60 if tag == "input" else 0.55,
                    "reason": f"Same {tag} type={type_val}",
                })

        # First stable class for container elements (form, div, nav, section…)
        # Catches id renames like #searchform → #wiki-search-form when the class is preserved.
        # Only fires when no candidates found yet.
        if not candidates and tag in ("form", "div", "nav", "section", "aside", "header", "footer"):
            classes = attrs.get("class") or []
            if isinstance(classes, str):
                classes = classes.split()
            stable = [c for c in classes if len(c) > 4 and not re.match(r"^(js-|is-|has-)", c)]
            for cls in stable[:2]:
                sel = f"{tag}.{cls}"
                cls_matches = curr_soup.select(sel)
                # Accept up to 3 matches — pick the first with a non-dynamic stable id
                if cls_matches and len(cls_matches) <= 3:
                    for m in cls_matches:
                        m_id = _attr_str(m.attrs.get("id", ""))
                        if m_id and not _is_dynamic_id(m_id):
                            candidates.append({
                                "selector": f"#{m_id}", "html": str(m)[:500],
                                "confidence": 0.72, "reason": f"Same {tag} with class '{cls}'",
                            })
                            break
                    else:
                        # No stable id found — use the class selector
                        m = cls_matches[0]
                        candidates.append({
                            "selector": sel, "html": str(m)[:500],
                            "confidence": 0.65, "reason": f"Same {tag} with class '{cls}'",
                        })
                if candidates:
                    break

        # Fuzzy ID match — IDs sharing significant word parts
        id_val = _attr_str(attrs.get("id", ""))
        if id_val and not _is_dynamic_id(id_val) and len(id_val) >= 3:
            id_parts = set(re.split(r'[-_]', id_val.lower()))
            id_parts.discard("")
            if id_parts:
                for el in curr_soup.find_all(tag):
                    curr_id = _attr_str(el.attrs.get("id", ""))
                    if not curr_id or curr_id == id_val or _is_dynamic_id(curr_id):
                        continue
                    curr_parts = set(re.split(r'[-_]', curr_id.lower()))
                    curr_parts.discard("")
                    overlap = id_parts & curr_parts
                    if overlap and len(overlap) >= max(1, min(len(id_parts), len(curr_parts)) - 1):
                        sel = f"#{curr_id}"
                        if not any(c["selector"] == sel for c in candidates):
                            candidates.append({
                                "selector": sel, "html": str(el)[:500],
                                "confidence": 0.70,
                                "reason": f"Similar ID (shared parts: {', '.join(sorted(overlap))})",
                            })
                            break

        # Similar data-testid/data-cy value (prefix/suffix match)
        for s_attr in ("data-testid", "data-cy", "data-test"):
            s_val = _attr_str(attrs.get(s_attr, ""))
            if not s_val or len(s_val) < 2:
                continue
            if any(c.get("confidence", 0) >= 0.90 for c in candidates):
                break
            for el in curr_soup.find_all(True, {s_attr: True}):
                curr_val = _attr_str(el.attrs.get(s_attr, ""))
                if curr_val == s_val or not curr_val:
                    continue
                if (curr_val.lower().startswith(s_val.lower())
                        or s_val.lower().startswith(curr_val.lower())):
                    sel = f'[{s_attr}="{curr_val}"]'
                    if not any(c["selector"] == sel for c in candidates):
                        candidates.append({
                            "selector": sel, "html": str(el)[:500],
                            "confidence": 0.72,
                            "reason": f"Similar {s_attr} ('{s_val}' → '{curr_val}')",
                        })
                        break

        # Structural position — same tag at same sibling index in identifiable parent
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
                    p_id = _attr_str(parent.attrs.get("id", ""))
                    p_testid = _attr_str(parent.attrs.get("data-testid", ""))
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
                            m_testid = _attr_str(m.attrs.get("data-testid", ""))
                            m_id = _attr_str(m.attrs.get("id", ""))
                            if m_testid:
                                sel = f'[data-testid="{m_testid}"]'
                            elif m_id and not _is_dynamic_id(m_id):
                                sel = f"#{m_id}"
                            else:
                                continue
                            if not any(c["selector"] == sel for c in candidates):
                                candidates.append({
                                    "selector": sel, "html": str(m)[:500],
                                    "confidence": 0.68,
                                    "reason": "Same tag at same structural position",
                                })
                                break

        return sorted(candidates, key=lambda x: x["confidence"], reverse=True)

    def _make_observations(
        self,
        selector: str,
        prev_el,
        curr_el,
        candidates: list[dict],
        engine_hint: str,
    ) -> str:
        from bs4 import Tag

        lines: list[str] = []
        if not isinstance(prev_el, Tag):
            lines.append(f"WARNING: '{selector}' was NOT found in previous HTML — may be an auto-discovered selector.")
        else:
            tag = prev_el.name or "?"
            attrs = prev_el.attrs or {}
            parts = [f"Found in previous HTML: <{tag}>"]
            for a in ("id", "data-testid", "aria-label", "name", "type"):
                v = _attr_str(attrs.get(a, ""))
                if v:
                    parts.append(f"{a}='{v[:50]}'")
            text = prev_el.get_text(strip=True)[:50]
            if text:
                parts.append(f"text='{text}'")
            lines.append("  ".join(parts))

        if curr_el:
            lines.append(f"ANOMALY: '{selector}' IS found in current HTML — double-check breakage.")
        else:
            lines.append(f"Confirmed: '{selector}' NOT found in current HTML.")

        if candidates:
            best = candidates[0]
            lines.append(
                f"Best candidate in current HTML: '{best['selector']}' "
                f"(conf={best['confidence']:.0%}, {best['reason']})"
            )
        else:
            lines.append("No candidates in current HTML — element likely removed entirely.")

        if engine_hint and (not candidates or engine_hint != candidates[0]["selector"]):
            lines.append(f"Rule-engine hint (cross-check): '{engine_hint}'")

        return "\n".join(lines)

    def _page_diff(self, prev_soup, curr_soup) -> str:
        key_tags = ("form", "input", "button", "a", "h1", "h2", "h3", "nav", "main")
        changes: list[str] = []
        for t in key_tags:
            p = len(prev_soup.find_all(t))
            c = len(curr_soup.find_all(t))
            if p != c:
                changes.append(f"<{t}>: {p}→{c}")
        if not changes:
            return "No significant tag-count changes between pages."
        return "Tag count changes: " + ", ".join(changes)


# ── BeautifulSoup helpers (module-level, reused by HealerAgent too) ───────────

def _css_select_one(soup, selector: str):
    try:
        return soup.select_one(selector)
    except Exception:
        return None


def _attr_str(val) -> str:
    if isinstance(val, list):
        val = " ".join(val)
    return str(val).strip()


def _is_dynamic_id(id_val: str) -> bool:
    return bool(
        re.search(r"\d{4,}", id_val)
        or re.search(r"[0-9a-f]{6,}", id_val, re.I)
        or re.search(r"__[A-Z0-9]{4,}", id_val)
        or len(id_val) > 32
    )


def _parent_chain(el, depth: int = 3) -> str:
    from bs4 import Tag

    parts: list[str] = []
    node = el.parent
    for _ in range(depth):
        if node is None or not isinstance(node, Tag) or node.name in ("html", "[document]", "body"):
            break
        attrs = node.attrs or {}
        attr_parts: list[str] = []
        for a in ("id", "class", "data-testid", "role", "aria-label"):
            v = _attr_str(attrs.get(a, ""))
            if v:
                attr_parts.append(f'{a}="{v[:40]}"')
        tag = node.name or "div"
        parts.append(f"<{tag} {' '.join(attr_parts[:3])}>")
        node = node.parent
    return " > ".join(reversed(parts)) if parts else ""


def _form_ancestor(el) -> Optional[str]:
    from bs4 import Tag

    node = el.parent
    while node and isinstance(node, Tag):
        if node.name == "form":
            return str(node)[:2000]
        node = node.parent
    return None


def _siblings(el) -> str:
    from bs4 import Tag

    if not el.parent or not isinstance(el.parent, Tag):
        return ""
    parts: list[str] = []
    for sib in el.parent.children:
        if not isinstance(sib, Tag):
            continue
        if sib is el:
            parts.append(f"<<THIS: {str(sib)[:250]}>>")
        else:
            parts.append(str(sib)[:150])
    return "\n".join(parts[:8])
