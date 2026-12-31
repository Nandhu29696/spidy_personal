"""Small helpers for sentences SPIDY writes in code."""


def count(n: int, noun: str) -> str:
    """"1 reminder", "3 reminders": never "reminder(s)"."""
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"
