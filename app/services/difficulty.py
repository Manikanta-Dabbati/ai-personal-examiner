"""Adaptive difficulty engine.

Decides the next question difficulty from recent performance. The rules are
deliberately simple and explainable:

    8-10 average  -> step difficulty UP
    5-7  average  -> keep difficulty
    0-4  average  -> step difficulty DOWN

Until the learner has answered MIN_ANSWERS_BEFORE_ADAPT questions in the
topic, the starting difficulty is kept (not enough evidence to adapt).
"""
from dataclasses import dataclass

from app.config import (
    DEMOTE_AVG,
    DIFFICULTY_ORDER,
    MIN_ANSWERS_BEFORE_ADAPT,
    PROMOTE_AVG,
    RECENT_WINDOW,
)


@dataclass
class DifficultyDecision:
    difficulty: str
    reason: str


def _step(current: str, direction: int) -> str:
    """Move one rung up (+1) or down (-1) the difficulty ladder."""
    index = DIFFICULTY_ORDER.index(current)
    new_index = max(0, min(len(DIFFICULTY_ORDER) - 1, index + direction))
    return DIFFICULTY_ORDER[new_index]


def decide_next_difficulty(
    current_difficulty: str,
    recent_scores: list[float],
    topic_answer_count: int,
    starting_difficulty: str | None = None,
) -> DifficultyDecision:
    """Decide the next difficulty from the most recent scores.

    recent_scores should be newest-last. Only the last RECENT_WINDOW scores
    are considered -- recent performance matters more than old performance.
    """
    # Not enough evidence yet: keep the session's difficulty.
    if topic_answer_count < MIN_ANSWERS_BEFORE_ADAPT:
        keep = starting_difficulty or current_difficulty
        return DifficultyDecision(
            difficulty=keep,
            reason=f"Only {topic_answer_count} answer(s) so far -- keeping the "
            f"{keep} starting difficulty until more is known.",
        )

    window = recent_scores[-RECENT_WINDOW:]
    average = sum(window) / len(window)
    latest = window[-1]

    # A sudden drop after strong performance (e.g. promoted to hard, then
    # scored 4) means the current level is too high -- step down immediately
    # instead of letting older good scores mask it.
    if latest <= DEMOTE_AVG and len(window) > 1:
        earlier_average = sum(window[:-1]) / len(window[:-1])
        if earlier_average >= PROMOTE_AVG:
            new_difficulty = _step(current_difficulty, -1)
            reason = (
                f"Scored {latest:.0f}/10 on the last question after a strong "
                f"{earlier_average:.1f}/10 average -- stepping down to "
                f"{new_difficulty} to rebuild confidence."
            )
            return DifficultyDecision(new_difficulty, reason)

    if average >= PROMOTE_AVG:
        new_difficulty = _step(current_difficulty, +1)
        if new_difficulty == current_difficulty:
            reason = (
                f"Recent average {average:.1f}/10 is excellent -- staying at "
                f"{current_difficulty}, the highest difficulty."
            )
        else:
            reason = (
                f"Recent average {average:.1f}/10 (last {len(window)} scores) is "
                f"strong -- stepping difficulty up to {new_difficulty}."
            )
        return DifficultyDecision(new_difficulty, reason)

    if average <= DEMOTE_AVG:
        new_difficulty = _step(current_difficulty, -1)
        if new_difficulty == current_difficulty:
            reason = (
                f"Recent average {average:.1f}/10 is low -- staying at "
                f"{current_difficulty}, the easiest difficulty."
            )
        else:
            reason = (
                f"Recent average {average:.1f}/10 (last {len(window)} scores) is "
                f"weak -- stepping difficulty down to {new_difficulty} to rebuild "
                f"confidence."
            )
        return DifficultyDecision(new_difficulty, reason)

    return DifficultyDecision(
        current_difficulty,
        f"Recent average {average:.1f}/10 is steady -- maintaining "
        f"{current_difficulty} difficulty.",
    )
