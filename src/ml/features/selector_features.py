import re

def extract_selector_features(selector: str) -> dict:
    """Extract 15 CSS selector features."""
    return {
        "length": len(selector),
        "num_classes": selector.count('.'),
        "num_ids": selector.count('#'),
        "num_attributes": selector.count('['),
        "num_descendants": selector.count(' '),
        "num_children": selector.count('>'),
        "num_siblings": selector.count('+') + selector.count('~'),
        "has_nth_child": 1 if ':nth-child' in selector else 0,
        "has_first_child": 1 if ':first-child' in selector else 0,
        "has_last_child": 1 if ':last-child' in selector else 0,
        "has_pseudoclass": 1 if ':' in selector else 0,
        "has_dynamic_id": 1 if re.search(r'#\w*\d{3,}\w*', selector) else 0,
        "depth": selector.count(' ') + selector.count('>') + 1,
        "num_tags": len(re.findall(r'\b[a-z1-6]+\b', selector.lower())),
        "is_absolute": 1 if selector.startswith('html') or selector.startswith('body') else 0
    }
