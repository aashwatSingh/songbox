from __future__ import annotations

import numpy as np
import pytest

from app import singing
from app.singing import SAMPLE_RATE, find_singing, find_skipped


def _stem(*parts: tuple[float, float]) -> np.ndarray:
    """Noise at (seconds, loudness) for each part, standing in for a separated vocal stem."""
    noise = np.random.default_rng(0)
    return np.concatenate(
        [noise.normal(0, level, int(seconds * SAMPLE_RATE)) for seconds, level in parts]
    ).astype(np.float32)


@pytest.fixture
def voice_everywhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        singing, "get_speech_timestamps", lambda samples: [{"start": 0, "end": len(samples)}]
    )


def test_an_instrumental_has_no_singing() -> None:
    """Uses the real speech detector: loud sound without a voice must not reach Whisper."""
    assert find_singing(_stem((5, 0.1))) == []


@pytest.mark.usefixtures("voice_everywhere")
def test_only_long_gaps_are_left_out() -> None:
    parts = find_singing(_stem((3, 0.1), (1, 0.0001), (3, 0.1), (5, 0.0001), (3, 0.1)))

    assert parts == [pytest.approx((0, 7.4)), pytest.approx((11.6, 15))]


def test_singing_the_speech_detector_misses_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """The bug this module replaces: one short detection used to discard the rest of the song."""
    monkeypatch.setattr(
        singing, "get_speech_timestamps", lambda samples: [{"start": 0, "end": SAMPLE_RATE}]
    )

    assert find_singing(_stem((30, 0.1))) == [pytest.approx((0, 30))]


@pytest.mark.usefixtures("voice_everywhere")
def test_a_long_stretch_without_words_is_found() -> None:
    samples = _stem((30, 0.1))

    assert find_skipped(samples, [(0, 9), (20, 28)]) == [pytest.approx((9, 20))]
    assert find_skipped(samples, [(0, 9), (12, 30)]) == []


def test_a_stretch_without_a_voice_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(singing, "get_speech_timestamps", lambda samples: [])

    assert find_skipped(_stem((30, 0.1)), [(0, 9)]) == []
