"""Finds where someone is singing in a separated vocal stem."""

from __future__ import annotations

import numpy as np
from faster_whisper.vad import get_speech_timestamps

SAMPLE_RATE = 16_000

_FRAMES_PER_SECOND = 50
# Sound this far below the loud singing is a gap between lines.
_GAP_DB = 35
_PADDING_SECONDS = 0.4
# A loud stretch this long without a single word was probably skipped.
_SKIPPED_SECONDS = 4.0

Span = tuple[float, float]


def find_singing(samples: np.ndarray) -> list[Span]:
    """Return the (start, end) seconds that Whisper should listen to; empty for an instrumental.

    faster-whisper's own filter is a speech detector. It is reliable about whether a stem contains
    a voice at all, but not about where: on one rock song it dropped 59% of the sung words before
    Whisper heard them. Loudness finds the parts instead, because the gaps in a separated stem are
    close to silent.
    """
    if _voice_seconds(samples) == 0:
        return []
    duration = len(samples) / SAMPLE_RATE
    return [
        (max(0.0, start - _PADDING_SECONDS), min(duration, end + _PADDING_SECONDS))
        for start, end in _loud_spans(samples, join_gaps_under=2.0)
    ]


def find_skipped(samples: np.ndarray, words: list[Span]) -> list[Span]:
    """Return the sung stretches that came back without any words.

    Whisper sometimes gives up on a whole 30-second window, however clear the singing is. Loud
    synths can end up in a vocal stem too, so the speech detector has to hear a voice for at least
    half of the stretch.
    """
    skipped: list[Span] = []
    for start, end in _loud_spans(samples, join_gaps_under=1.0):
        silent_since = start
        for word_start, word_end in sorted(words):
            if word_end > start and word_start < end:
                skipped.append((silent_since, word_start))
                silent_since = max(silent_since, word_end)
        skipped.append((silent_since, end))
    return [
        (start, end)
        for start, end in skipped
        if end - start >= _SKIPPED_SECONDS
        and _voice_seconds(samples[int(start * SAMPLE_RATE) : int(end * SAMPLE_RATE)])
        >= (end - start) / 2
    ]


def _voice_seconds(samples: np.ndarray) -> float:
    return sum(part["end"] - part["start"] for part in get_speech_timestamps(samples)) / SAMPLE_RATE


def _loud_spans(samples: np.ndarray, join_gaps_under: float) -> list[Span]:
    frame_size = SAMPLE_RATE // _FRAMES_PER_SECOND
    frames = samples[: len(samples) // frame_size * frame_size].reshape(-1, frame_size)
    if len(frames) == 0:
        return []
    loudness_db = 10 * np.log10(np.mean(frames**2, axis=1) + 1e-12)
    is_loud = loudness_db > np.percentile(loudness_db, 95) - _GAP_DB
    changes = np.flatnonzero(np.diff(np.concatenate(([0], is_loud.astype(int), [0]))))

    spans: list[Span] = []
    for start, end in (changes.reshape(-1, 2) / _FRAMES_PER_SECOND).tolist():
        if spans and start - spans[-1][1] < join_gaps_under:
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((start, end))
    return spans
