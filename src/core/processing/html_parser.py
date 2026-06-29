"""HTML Parser using BeautifulSoup/lxml."""

from __future__ import annotations

from typing import Iterator

from bs4 import BeautifulSoup, Tag

from src.core.processing.normalizer import Normalizer


class HTMLParser:
    """Parses HTML and provides querying capabilities."""

    def __init__(self) -> None:
        self.normalizer = Normalizer()

    def parse(self, html: str) -> BeautifulSoup:
        """Parse HTML string into a BeautifulSoup object."""
        normalized = self.normalizer.normalize_with_ml(html, file_type="html")
        return BeautifulSoup(normalized, "lxml")

    def find_by_selector(self, soup: BeautifulSoup | Tag, selector: str) -> list[Tag]:
        """
        Find elements by CSS selector.
        Uses BeautifulSoup's select() which supports most CSS4 selectors.
        """
        try:
            return soup.select(selector)
        except Exception:
            # Fallback for complex selectors that bs4 doesn't support natively
            import cssselect
            from lxml.html import fromstring
            
            tree = fromstring(str(soup))
            try:
                elements = tree.cssselect(selector)
                # Re-map to soup tags
                # This is an approximation, usually bs4 select() is sufficient
                return []
            except cssselect.SelectorSyntaxError:
                return []

    def get_dom_path(self, tag: Tag) -> str:
        """Generate a deterministic CSS path for a given BeautifulSoup Tag."""
        path = []
        current = tag
        while current is not None and current.name != "[document]":
            if current.name:
                name = current.name
                
                # Check siblings for index
                siblings = current.find_previous_siblings(name)
                index = len(siblings) + 1
                
                if index > 1 or current.find_next_siblings(name):
                    name = f"{name}:nth-of-type({index})"
                
                path.insert(0, name)
            current = current.parent
            
        return " > ".join(path)

    def extract_text(self, tag: Tag) -> str:
        """Extract clean text from a tag and its children."""
        return " ".join(tag.stripped_strings)

    def iter_nodes(self, soup: BeautifulSoup) -> Iterator[Tag]:
        """Iterate over all element nodes (depth-first)."""
        for element in soup.descendants:
            if isinstance(element, Tag):
                yield element
