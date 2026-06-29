"""Internal uniform representation of the DOM Tree."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from bs4 import Tag


@dataclass
class DOMNode:
    """A single node in our internal DOM representation."""
    tag: str
    attributes: dict[str, str] = field(default_factory=dict)
    text: str = ""
    dom_path: str = ""
    is_component_root: bool = False
    children: list["DOMNode"] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dict for serialization."""
        return {
            "tag": self.tag,
            "attributes": self.attributes,
            "text": self.text,
            "dom_path": self.dom_path,
            "is_component_root": self.is_component_root,
            "children": [c.to_dict() for c in self.children]
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DOMNode":
        """Reconstruct from dict."""
        node = cls(
            tag=data["tag"],
            attributes=data.get("attributes", {}),
            text=data.get("text", ""),
            dom_path=data.get("dom_path", ""),
            is_component_root=data.get("is_component_root", False)
        )
        node.children = [cls.from_dict(c) for c in data.get("children", [])]
        return node


class DOMTreeBuilder:
    """Builds our internal DOMNode tree from BeautifulSoup or AST."""

    def __init__(self) -> None:
        self.node_count = 0

    def build_from_bs4(self, soup: Tag, parser_ref: Any = None) -> DOMNode:
        """
        Recursively build DOMNode tree from a BeautifulSoup Tag.
        
        Args:
            soup: The BeautifulSoup Tag.
            parser_ref: Reference to HTMLParser instance to calculate paths.
        """
        tag_name = soup.name or "text"
        
        if tag_name == "[document]":
            # Skip document root, build children
            root = DOMNode(tag="root")
            for child in soup.children:
                if isinstance(child, Tag):
                    root.children.append(self.build_from_bs4(child, parser_ref))
            return root

        attrs = {}
        for k, v in soup.attrs.items():
            if isinstance(v, list):
                attrs[k] = " ".join(str(i) for i in v)
            else:
                attrs[k] = str(v)

        text_content = ""
        if soup.string and not isinstance(soup.string, type(soup)):
            text_content = soup.string.strip()

        dom_path = parser_ref.get_dom_path(soup) if parser_ref else ""

        node = DOMNode(
            tag=tag_name,
            attributes=attrs,
            text=text_content,
            dom_path=dom_path,
        )
        self.node_count += 1

        for child in soup.children:
            if isinstance(child, Tag):
                node.children.append(self.build_from_bs4(child, parser_ref))

        return node

    def serialize(self, root: DOMNode) -> str:
        """Serialize tree to JSON."""
        return json.dumps(root.to_dict())

    def deserialize(self, json_str: str) -> DOMNode:
        """Deserialize tree from JSON."""
        data = json.loads(json_str)
        return DOMNode.from_dict(data)
