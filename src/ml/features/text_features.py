def extract_text_features(text: str) -> dict:
    """Extract NLP features for selectors or node text."""
    words = text.split()
    return {
        "num_words": len(words),
        "num_chars": len(text),
        "num_uppercase": sum(1 for c in text if c.isupper()),
        "num_digits": sum(1 for c in text if c.isdigit()),
        "has_action_verb": 1 if any(w.lower() in ["click", "submit", "save", "cancel", "login"] for w in words) else 0
    }
