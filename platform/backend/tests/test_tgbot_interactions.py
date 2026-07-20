"""The "human typing" pause must stay proportional — and short (measured fix, 2026-07-20).

The bug this pins shut: the band was `min(1.0 + len/60, 2.5)`, which saturates at **91 characters**. Every
realistic reply is longer than that, so a curve documented as "length-proportional" was in practice a flat
2.5s on every typed reply — including `/start` and the promo-code payoff, the two highest-intent moments in
the funnel. Measured against ~100ms of real server work, the pause WAS the latency.

Nothing asserted the proportionality the docstring promised, which is why it could drift into a constant.
These tests assert the shape of the curve, not specific magic numbers, so the band can be retuned without
being allowed to flat-line again.
"""

from app.tgbot.interactions import (
    _CHARS_PER_SECOND,
    _MAX_LATENCY_S,
    _MIN_LATENCY_S,
    _human_latency,
)


def test_pause_stays_within_the_band():
    for text in ("", "x", "y" * 50, "z" * 10_000):
        assert _MIN_LATENCY_S <= _human_latency(text) <= _MAX_LATENCY_S


def test_pause_actually_grows_with_length():
    """The property the old curve only claimed: a longer reply waits longer.

    Both lengths are deliberately REALISTIC (a short bot reply and an onboarding screen). Probing at, say,
    50 vs 200 characters would have passed even on the broken curve, because 50 sat below its saturation
    point — the comparison has to happen where our actual replies live or it proves nothing.
    """
    short = _human_latency("x" * 100)
    long = _human_latency("x" * 300)
    assert long > short, "the pause is constant across real reply lengths — 'proportional' in name only"


def test_realistic_replies_land_inside_the_band_not_on_the_ceiling():
    """THE regression guard. Saturation must sit beyond the longest screen we actually send.

    A band that caps at 91 chars makes every real reply hit the ceiling, which is how a constant delay
    disguised itself as a proportional one. Onboarding copy runs to ~360 characters, so the curve has to
    still be climbing there.
    """
    saturation_len = (_MAX_LATENCY_S - _MIN_LATENCY_S) * _CHARS_PER_SECOND
    assert saturation_len >= 350, (
        f"curve saturates at {saturation_len:.0f} chars — shorter than the onboarding copy, "
        "so every reply would pause the maximum again"
    )
    # A typical short reply must be visibly quicker than the cap, not equal to it.
    assert _human_latency("x" * 90) < _MAX_LATENCY_S


def test_the_pause_is_short_enough_for_the_funnel():
    """/start and the promo payoff are the funnel's most expensive screens; seconds of silence cost users."""
    assert _MAX_LATENCY_S <= 1.5, "the maximum pause is long enough to read as the bot being broken"
