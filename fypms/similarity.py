"""Proposal similarity: term-frequency cosine similarity of title + abstract (0-100)."""
import math
import re
from collections import Counter

STOP = set("""a an and are as at be by for from has have in is it its of on or that the this to was were will with
we our their they using use used based system project application app web into over under can able also
more most such than then these those which who whom within without""".split())


def tokens(text: str):
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w for w in words if len(w) > 2 and w not in STOP]


def vector(title: str, abstract: str) -> Counter:
    return Counter(tokens(title) * 2 + tokens(abstract))     # title words weigh double


def cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(a[k] * b[k] for k in a.keys() & b.keys())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def most_similar(title, abstract, others):
    """others: iterable of (id, title, abstract). Returns (score_percent, id or None)."""
    mine = vector(title, abstract)
    best, best_id = 0.0, None
    for oid, otitle, oabstract in others:
        score = cosine(mine, vector(otitle, oabstract))
        if score > best:
            best, best_id = score, oid
    return round(best * 100, 1), best_id
