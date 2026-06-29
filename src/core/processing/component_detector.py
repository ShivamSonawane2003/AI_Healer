"""Detects reusable React/Vue components in the DOM tree."""

from __future__ import annotations

import logging
import re

from bs4 import Tag

from src.core.processing.dom_tree import DOMNode

logger = logging.getLogger(__name__)


class ComponentDetector:
    """Heuristics-based component boundary detector."""

    def __init__(self) -> None:
        # Signatures of typical component roots (data-testid, custom tags, BEM classes)
        self.react_root_regex = re.compile(r"^[A-Z][a-zA-Z0-9]*$")
        self.css_module_regex = re.compile(r"^[a-zA-Z0-9]+_[a-zA-Z0-9]+__[a-zA-Z0-9]{5}$")
        self.styled_comp_regex = re.compile(r"^sc-[a-zA-Z0-9]+$")

    def detect_in_bs4(self, tag: Tag) -> bool:
        """
        Determine if a BeautifulSoup tag is likely the root of a reusable component.
        """
        # 1. Custom elements (Web Components or raw JSX tags if preserved)
        if tag.name and "-" in tag.name:
            return True
        if tag.name and self.react_root_regex.match(tag.name):
            return True

        # 2. data-testid attribute
        if "data-testid" in tag.attrs or "data-test-id" in tag.attrs:
            return True
            
        # 3. data-component attribute
        if "data-component" in tag.attrs:
            return True

        # 4. Class name heuristics
        classes = tag.attrs.get("class", [])
        if isinstance(classes, list):
            for cls in classes:
                if self.css_module_regex.match(cls) or self.styled_comp_regex.match(cls):
                    return True
                if cls.lower().endswith(("-wrapper", "-container", "-root")):
                    return True

        return False

    def mark_components_in_tree(self, root: DOMNode) -> None:
        """Recursively mark component roots in our internal DOMTree."""
        # Check current node
        is_comp = False
        
        if root.tag and "-" in root.tag:
            is_comp = True
        elif "data-testid" in root.attributes or "data-test-id" in root.attributes:
            is_comp = True
        elif "data-component" in root.attributes:
            is_comp = True
        else:
            cls_str = root.attributes.get("class", "")
            classes = cls_str.split()
            for cls in classes:
                if self.css_module_regex.match(cls) or self.styled_comp_regex.match(cls):
                    is_comp = True
                    break
                if cls.lower().endswith(("-wrapper", "-container", "-root")):
                    is_comp = True
                    break
                    
        root.is_component_root = is_comp

        for child in root.children:
            self.mark_components_in_tree(child)
