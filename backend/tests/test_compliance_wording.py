"""A document that is only due must never read as expired to the model."""
from app.tools.compliance import _when


def test_the_overview_words_say_expired_only_after_the_date() -> None:
    assert _when(-3) == "expired 3 days ago" and _when(-1) == "expired 1 day ago"
    assert _when(0) == "still valid, expires today"
    assert _when(1) == "still valid, expires in 1 day" and _when(30) == "still valid, expires in 30 days"
