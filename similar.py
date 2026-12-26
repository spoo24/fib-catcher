"""Finds facts that say nearly the same thing, by comparing their main words."""

import re

SAME = 0.6  # share of main words two facts must have in common

SMALL_WORDS = set(
    "a an and are as at be because by can for from has have in into is it its more of on or "
    "than that the their them they this through to was when which while with".split())


def _main_words(text):
    words = re.findall(r"\w+", text.lower().replace("'", ""))
    return {word.rstrip("s") for word in words if word not in SMALL_WORDS}


def is_similar(first, second):
    a, b = _main_words(first), _main_words(second)
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= SAME


def is_repeat(text, earlier):
    return any(is_similar(text, other) for other in earlier)
