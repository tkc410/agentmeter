"""Argument normalization, token-set similarity and result/error fingerprints. Standard library only.

Normalization is what makes two calls "the same": lowercase, split into word tokens, drop stopwords
and filler words that agents add when they rephrase ("latest", "official", a year), and strip
common suffixes so "prices", "pricing" and "price" agree. Similarity is Jaccard over the token sets.
Numbers that are not years stay, so `page-1` and `page-2` are different calls.
"""
from __future__ import annotations

import hashlib
import json
import re

STOPWORDS = frozenset("""a an the of for in on at to and or with what whats is are was how does do did by from
about me my our please can you find get show tell give""".split())
FILLER = frozenset("""latest current official exact exactly updated new today now recent info information
details again""".split())
_YEAR = re.compile(r"^(19|20)\d\d$")
_WORD = re.compile(r"[a-z0-9]+")
_SUFFIXES = ("ing", "es", "ed", "s", "e")


def _stem(w: str) -> str:
    if len(w) > 4 and not w.isdigit():
        for suf in _SUFFIXES:
            if w.endswith(suf):
                return w[: -len(suf)]
    return w


def text_tokens(text: str) -> set[str]:
    out = set()
    for w in _WORD.findall(str(text).lower()):
        if w in STOPWORDS or w in FILLER or _YEAR.match(w):
            continue
        out.add(_stem(w))
    return out


def arg_tokens(args) -> set[str]:
    """Tokens of a tool's arguments. Strings contribute their words; other scalars contribute key=value."""
    if args is None:
        return set()
    if isinstance(args, str):
        return text_tokens(args)
    if isinstance(args, dict):
        toks: set[str] = set()
        for k in sorted(args):
            v = args[k]
            if isinstance(v, str):
                toks |= text_tokens(v)
            elif isinstance(v, (dict, list, tuple)):
                toks |= arg_tokens(v)
            else:
                toks.add(f"{k}={v}")
        return toks
    if isinstance(args, (list, tuple)):
        toks = set()
        for v in args:
            toks |= arg_tokens(v)
        return toks
    return {str(args).lower()}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def similarity(args_a, args_b) -> float:
    return jaccard(arg_tokens(args_a), arg_tokens(args_b))


def signature(name: str, args) -> str:
    """Exact identity of a call: tool name + canonical JSON of its arguments."""
    return name + ":" + json.dumps(args, sort_keys=True, default=str)


def result_hash(result) -> str:
    """Fingerprint of a tool result after normalizing case and whitespace."""
    text = result if isinstance(result, str) else json.dumps(result, sort_keys=True, default=str)
    norm = " ".join(str(text).lower().split())
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


_IDS = re.compile(r"\b(?=[0-9a-f-]*\d)[0-9a-f-]{6,}\b|\d{4,}")


def error_class(error: str) -> str:
    """Error with request ids, timestamps and other long numbers masked, so repeats compare equal."""
    s = _IDS.sub("#", str(error).lower())
    return " ".join(s.split())[:80]
