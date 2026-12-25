"""Scoring and win rules. Plain code, no AI."""

WIN_SCORE = 50
MAX_ROUNDS = 8

CATCH_POINTS = 10
EXPLAIN_POINTS = 5
MISSED_LIE_POINTS = 10
WRONG_OBJECTION_POINTS = 5


def score_turn(is_lie, objected, explained=False):
    """Return (outcome, player points, AI points) for one statement."""
    if objected and is_lie:
        return "caught", CATCH_POINTS + (EXPLAIN_POINTS if explained else 0), 0
    if objected:
        return "wrong_objection", 0, WRONG_OBJECTION_POINTS
    if is_lie:
        return "missed", 0, MISSED_LIE_POINTS
    return "continue", 0, 0


def reached_win_score(player, ai):
    return player >= WIN_SCORE or ai >= WIN_SCORE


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
