"""Finds facts that say nearly the same thing, by comparing their main words."""

import re

SAME = 0.6  # share of main words two facts must have in common

SMALL_WORDS = set(
    "a an and are as at be because by can for from has have in into is it its more of on or "
    "than that the their them they this through to was when which while with".split())


def _main_words(text):
    words = re.findall(r"\w+", re.sub("['\u2019]", "", text.lower()))
    return {word.rstrip("s") for word in words if word not in SMALL_WORDS}


def is_similar(first, second):
    a, b = _main_words(first), _main_words(second)
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= SAME


def is_repeat(text, earlier):
    return any(is_similar(text, other) for other in earlier)


def same_subject(first, second, topic=""):
    """True if two subjects are about the same thing, however they are worded.

    A subject often starts with a name, as in "Mysore Pak, created in the palace kitchen", so
    the names are compared too. Words from the topic itself do not count.
    """
    if first == second:
        return True
    ignore = _main_words(topic)
    for a, b in ((first, second), (_name(first), _name(second))):
        a, b = _main_words(a) - ignore, _main_words(b) - ignore
        if a and b and len(a & b) / min(len(a), len(b)) >= SAME:
            return True
    return False


def _name(subject):
    return re.split(r"[,:;(]|\s[-\u2013\u2014]\s", subject)[0]
