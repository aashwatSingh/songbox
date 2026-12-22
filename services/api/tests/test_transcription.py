from __future__ import annotations

from pathlib import Path

import pytest
from faster_whisper.audio import decode_audio

from app.transcription import (
    AlignmentError,
    Word,
    _unflatten,
    align_phrases,
    align_words,
    run_transcription_and_alignment,
    transcribe_audio,
)


def test_faster_whisper_can_read_audio_with_the_installed_av(synthetic_wav: Path) -> None:
    """An av release it doesn't support makes every transcription fail. Needs no speech model."""
    assert decode_audio(str(synthetic_wav)).size > 0


def test_transcribe_audio_returns_an_empty_transcript_when_no_speech_is_found(
    synthetic_wav: Path,
) -> None:
    # A pure sine tone has no voice in it at all. That
    # is a legitimate empty result (an instrumental-only track or a near-silent vocals stem after
    # separation are real, valid inputs too), not an error, so this must return a well-formed
    # empty Transcript rather than raising TranscriptionError.
    transcript = transcribe_audio(synthetic_wav)

    assert transcript.words == []
    assert transcript.text == ""
    assert transcript.language  # faster-whisper still identifies a language from the audio


def test_run_transcription_and_alignment_skips_alignment_when_no_speech_is_found(
    synthetic_wav: Path,
) -> None:
    # Aligning empty text is meaningless -- align_words() would just raise AlignmentError on it
    # -- so the orchestrator must skip alignment entirely and hand back an empty result labeled
    # "whisper_native" (trivially nothing for wav2vec2 to have changed) instead of raising.
    result = run_transcription_and_alignment(synthetic_wav, model_size="base")

    assert result.words == []
    assert result.aligner == "whisper_native"


def test_unflatten_groups_a_flat_list_by_given_lengths() -> None:
    flat = ["a", "b", "c", "d", "e"]
    grouped = _unflatten(flat, [2, 1, 2])
    assert grouped == [["a", "b"], ["c"], ["d", "e"]]


def test_align_words_produces_word_level_timings_in_order(synthetic_wav: Path) -> None:
    # A pure sine tone has no real speech, so wav2vec2 will align garbage confidently to
    # whatever text we give it -- this test proves the PIPELINE runs end-to-end and returns
    # well-formed, monotonically-ordered Word objects, not that the alignment is meaningful.
    words = align_words(synthetic_wav, "hello world")

    assert [w.text for w in words] == ["hello", "world"]
    assert [w.idx for w in words] == [0, 1]
    for word in words:
        assert word.start_ms >= 0
        assert word.end_ms >= word.start_ms
        assert 0.0 <= word.confidence <= 1.0
    # Word timings must be non-decreasing in start time -- forced_align guarantees monotonic
    # frame indices, so this should hold by construction; asserting it here catches a regression
    # in the frame-to-millisecond conversion, not just its presence.
    assert words[0].start_ms <= words[1].start_ms


def test_align_words_rejects_empty_text(synthetic_wav: Path) -> None:
    with pytest.raises(AlignmentError):
        align_words(synthetic_wav, "")


def test_align_words_handles_a_hyphenated_word(synthetic_wav: Path) -> None:
    # Regression test: the dictionary previously included the CTC blank ('-', index 0) alongside
    # every real label, so a literal hyphen in a word (e.g. "well-known") tokenized to include
    # index 0 and torchaudio.functional.forced_align(..., blank=0) rejected the whole target
    # tensor with "targets Tensor shouldn't contain blank index" -- crashing the entire request
    # for any track whose transcript contained a hyphenated word. This must now align cleanly.
    words = align_words(synthetic_wav, "a well-known song")

    assert [w.text for w in words] == ["a", "well-known", "song"]
    assert [w.idx for w in words] == [0, 1, 2]
    for word in words:
        assert word.start_ms >= 0
        assert word.end_ms >= word.start_ms
        assert 0.0 <= word.confidence <= 1.0


def test_align_words_keeps_numbers(synthetic_wav: Path) -> None:
    """The aligner has no digits, so "1979" used to vanish from the lyrics."""
    words = align_words(synthetic_wav, "back in 1979 again")

    assert [w.text for w in words] == ["back", "in", "1979", "again"]
    assert [w.idx for w in words] == [0, 1, 2, 3]
    assert [w.start_ms for w in words] == sorted(w.start_ms for w in words)
    assert words[2].end_ms <= max(words[2].start_ms, words[3].start_ms)


def test_align_words_drops_a_music_note_symbol(synthetic_wav: Path) -> None:
    words = align_words(synthetic_wav, "la la ♪ la")

    assert [w.text for w in words] == ["la", "la", "la"]
    assert [w.idx for w in words] == [0, 1, 2]


def test_align_words_raises_when_no_word_is_alignable(synthetic_wav: Path) -> None:
    with pytest.raises(AlignmentError):
        align_words(synthetic_wav, "1979 ♪ 42")


def _heard(*words: tuple[str, int, int]) -> list[Word]:
    return [
        Word(idx=0, text=text, start_ms=start_ms, end_ms=end_ms, confidence=0.9)
        for text, start_ms, end_ms in words
    ]


def test_align_phrases_keeps_each_phrase_near_where_whisper_heard_it(synthetic_wav: Path) -> None:
    phrases = [
        _heard(("hello", 200, 500), ("world", 500, 900)),
        _heard(("♪", 1000, 1100)),
        _heard(("again", 2000, 2300), ("1979", 2300, 2600)),
    ]

    words = align_phrases(synthetic_wav, phrases)

    assert [w.text for w in words] == ["hello", "world", "again", "1979"]
    assert [w.idx for w in words] == [0, 1, 2, 3]
    assert [w.start_ms for w in words] == sorted(w.start_ms for w in words)
    assert words[1].end_ms <= 1000
    assert 1400 <= words[2].start_ms <= 2900


def test_align_phrases_falls_back_to_whispers_timing(synthetic_wav: Path) -> None:
    """Too many letters for the time available can't be aligned, and must not lose the song."""
    crowded = _heard(("supercalifragilisticexpialidocious" * 4, 1000, 1010))

    words = align_phrases(synthetic_wav, [_heard(("hello", 100, 400)), crowded])

    assert words[1].start_ms == 1000
