"""The weighing rules of the Port (no web code here, so it's easy to test)."""

GRAMS_PER_POUND = 453.59237


def weigh(grams: float) -> dict:
    if grams < 0:
        raise ValueError("a crate can't weigh less than nothing")
    if grams < 1000:
        verdict = "light"
    elif grams <= 25000:
        verdict = "fair"
    else:
        verdict = "heavy"  # needs the crane
    return {
        "grams": float(grams),
        "kg": round(grams / 1000, 3),
        "pounds": round(grams / GRAMS_PER_POUND, 2),
        "verdict": verdict,
    }
