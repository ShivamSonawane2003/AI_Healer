def extract_dom_features(node: dict) -> dict:
    """Extract DOM context features from a given node representation."""
    return {
        "depth_in_tree": node.get("depth", 0),
        "num_children": len(node.get("children", [])),
        "num_attributes": len(node.get("attributes", {})),
        "has_text": 1 if node.get("text") else 0,
        "text_length": len(node.get("text", "")),
        "is_visible": 1 if node.get("visible", True) else 0,
        "width": node.get("width", 0.0),
        "height": node.get("height", 0.0),
        "area": node.get("width", 0.0) * node.get("height", 0.0),
        "is_clickable": 1 if node.get("tag") in ["a", "button"] or "onclick" in node.get("attributes", {}) else 0
    }
