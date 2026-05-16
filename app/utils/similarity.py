from Levenshtein import distance as lev_distance

def similarity(a: str, b: str) -> float:
    a = a or ""
    b = b or ""
    if not a and not b:
        return 1.0
    d = lev_distance(a.lower(), b.lower())
    m = max(len(a), len(b))
    return 1 - d / m if m else 1.0
