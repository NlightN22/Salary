def cycle_multipliers(plan: float, fact: float) -> tuple[float, float]:
    """Return the raw and Excel-bounded plan/fact multipliers."""
    ratio = float(plan) / float(fact) if fact and fact > 0 else 0.0
    return ratio, min(max(ratio, 0.3), 1.2)
