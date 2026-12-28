"""Scoring and win rules. Plain code, no AI."""

import random

import config

CATCH_POINTS = 10
EXPLAIN_POINTS = 5
AGREE_POINTS = 5   # for saying a true statement is true. Low, so always agreeing does not win
MISSED_LIE_POINTS = 10
WRONG_OBJECTION_POINTS = 10  # the same as a missed lie, so objecting to everything does not win

MOST_LIES = 2     # in one round
TWO_LIES = 0.25   # chance of a second lie, so players cannot relax after the first
WIN_SHARE = 0.8   # share of the highest possible score that wins the match early


def score_turn(is_lie, objected, explained=False, agreed=False):
    """Return (outcome, player points, AI points) for one statement.

    `agreed` means the player said it is true. Staying silent earns nothing.
    """
    if objected and is_lie:
        return "caught", CATCH_POINTS + (EXPLAIN_POINTS if explained else 0), 0
    if objected:
        return "wrong_objection", 0, WRONG_OBJECTION_POINTS
    if is_lie:
        return "missed", 0, MISSED_LIE_POINTS
    return "continue", AGREE_POINTS if agreed else 0, 0


def most_lies(statements):
    """The most lies a round can have. At least one statement stays true, if there are two."""
    return max(1, min(MOST_LIES, statements - 1))


def count_lies(statements):
    """How many lies to tell in a round. Usually one."""
    return most_lies(statements) if random.random() < TWO_LIES else 1


def win_score():
    """The score that ends a match early. It follows the match length in config.py."""
    lies = most_lies(config.STATEMENTS_PER_ROUND)
    highest = config.MAX_ROUNDS * (lies * (CATCH_POINTS + EXPLAIN_POINTS)
                                   + (config.STATEMENTS_PER_ROUND - lies) * AGREE_POINTS)
    return round(highest * WIN_SHARE / 5) * 5  # a multiple of 5, like the points


def reached_win_score(player, ai):
    return max(player, ai) >= win_score()


def winner(player, ai):
    if player == ai:
        return "draw"
    return "player" if player > ai else "ai"


def next_difficulty(current, player, ai):
    """Harder when the player is ahead, easier when behind. Range 1 to 3."""
    if player > ai:
        return min(3, current + 1)
    if player < ai:
        return max(1, current - 1)
    return current
