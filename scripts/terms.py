"""Tokenising shared by the router and the overlap audit."""

from __future__ import annotations

import re

STOPWORDS = frozenset("""
a about after all also am an and any are as at be been before but by can could did do does
for from had has have how i if in into is it its just me my need of on or our out please
should so some than that the their them then there these this to up use using want was we
were what when which while who will with would you your
""".split())

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_NO_UNDOUBLE = "lsz"


def stem(token: str) -> str:
    """Strip one plural, -ing, or -ed suffix so 'reviews' and 'reviewing' meet 'review'.

    Deliberately crude: it only has to map related words to the same string,
    not to a dictionary form ('creating' and 'create' stay apart).
    """
    if not token.isalpha():
        return token
    if len(token) > 5 and token.endswith("ing"):
        return _undouble(token[:-3])
    if len(token) > 4 and token.endswith("ed"):
        return _undouble(token[:-2])
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if token.endswith(("sses", "xes", "ches", "shes", "zes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def _undouble(stem_: str) -> str:
    """Collapse a doubled final consonant left by -ing/-ed: 'runn' -> 'run', 'add' stays."""
    if len(stem_) > 3 and stem_[-1] == stem_[-2] and stem_[-1] not in _NO_UNDOUBLE:
        return stem_[:-1]
    return stem_


def tokenize(text: str) -> list[str]:
    """Return lowercase [a-z0-9]+ tokens, stopwords and single characters dropped, then stemmed.

    Hyphenated names split into their parts, so 'review-diff' gives ['review', 'diff'].
    """
    tokens = _TOKEN_RE.findall(text.lower())
    return [stem(t) for t in tokens if len(t) > 1 and t not in STOPWORDS]
