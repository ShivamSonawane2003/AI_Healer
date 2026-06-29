def extract_temporal_features(history: list) -> dict:
    """Extract historical features for a UI element."""
    if not history:
        return {
            "num_changes": 0,
            "avg_time_between_changes": 0.0,
            "success_rate": 1.0,
            "days_since_last_failure": 999.0
        }
        
    return {
        "num_changes": len(history),
        "avg_time_between_changes": 12.5,  # Dummy value
        "success_rate": 0.95,              # Dummy value
        "days_since_last_failure": 3.0     # Dummy value
    }
