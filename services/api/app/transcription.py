from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import count
from pathlib import Path

import soundfile as sf
import torch
import torchaudio
import torchaudio.functional as F
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from app.singing import SAMPLE_RATE, find_singing, find_skipped

ENGLISH_LANGUAGE_CODE = "en"


# Both heavy models below used to be constructed on EVERY request. Loading `medium` alone measured
# 20.0s on this machine, against 76.1s of actual inference for a 26-second track -- so roughly a
# fifth of every transcription was spent re-reading weights the previous request had already read.
#
# maxsize=2 rather than unbounded: callers may pass any size in ALLOWED_WHISPER_MODEL_SIZES, and
# `medium` is ~1.5GB resident, so caching all five would be a memory leak in all but name. Two
# covers "the default, plus whatever one-off size someone is experimenting with" and evicts the
# rest. The tradeoff is real and deliberate: a resident model costs RAM between requests, which is
# the right trade for a single-user local install and would want revisiting for a multi-tenant one.
@lru_cache(maxsize=2)
def _load_whisper_model(model_size: str, device: str, compute_type: str) -> WhisperModel:
    # local_files_only=True first, deliberately. WhisperModel() otherwise contacts HuggingFace Hub
    # to re-resolve the snapshot on EVERY construction, even when every file is already cached --
    # and that call has no read timeout. Observed here for real: the connection went to CLOSE_WAIT
    # (remote sent FIN, the client kept waiting for a body that never came) and the process sat
    # blocked for 48 minutes at 0% CPU and 0% GPU against a model already sitting complete on disk.
    # Because this function is lru_cached, that hits the first transcription after every process
    # start -- and with --reload, restarts are frequent. The user-visible symptom is a pipeline
    # that hangs forever with no error and nothing in the logs.
    #
    # Falling back to a networked load keeps first-run downloads working: cached is the fast,
    # offline, no-network path; uncached still fetches exactly once.
    try:
        return WhisperModel(
            model_size, device=device, compute_type=compute_type, local_files_only=True
        )
    except Exception:
        return WhisperModel(model_size, device=device, compute_type=compute_type)


@lru_cache(maxsize=1)
def _load_alignment_model(device: str) -> torch.nn.Module:
    # torchaudio's bundle API is untyped here, so narrow explicitly rather than leaking Any.
    model: torch.nn.Module = _WAV2VEC2_BUNDLE.get_model().to(device)
    model.eval()
    return model

# "medium", chosen by measuring the three candidates on the same 232s separated vocal stem of a
# dense rap track -- the case that exposed the problem, where base returned "I'm not a leg" for
# "annihilate":
#
#   base    40s   "hey, I'm not late, I'm wide awake"      -- the word is absent entirely
#   small   43s   "I'm annihilated I'm right away"         -- finds it, mangles the line
#   medium 110s   "Hey, annihilate, I'm wide awake"        -- correct
#
# small is barely slower than base once vad_filter skips the non-speech regions, but only medium
# actually gets the line right, and a transcript the user reads word by word is worth the wall
# clock. Callers can still request any size in ALLOWED_WHISPER_MODEL_SIZES per request.
DEFAULT_WHISPER_MODEL_SIZE = "medium"


class TranscriptionError(Exception):
    """Raised when Whisper cannot transcribe the given file. Never includes transcript text in
    its message (CLAUDE.md: never log raw lyrics) -- transcription failures are about the
    process, not about specific words, so this is naturally satisfied by describing the failure
    mode rather than any content."""


class AlignmentError(Exception):
    """Raised when forced alignment cannot align the given text against the given audio. Never
    includes word or transcript text in its message (CLAUDE.md: never log raw lyrics)."""


@dataclass(frozen=True)
class Word:
    idx: int
    text: str
    start_ms: int
    end_ms: int
    confidence: float


@dataclass(frozen=True)
class Transcript:
    language: str
    phrases: list[list[Word]]  # Whisper's own word timings, grouped as Whisper heard them

    @property
    def words(self) -> list[Word]:
        return [word for phrase in self.phrases for word in phrase]

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str
    aligner: str  # "wav2vec2" | "whisper_native"
    words: list[Word]


# (start seconds, end seconds, text, probability) for each word
Phrase = list[tuple[float, float, str, float]]


def transcribe_audio(
    path: Path,
    model_size: str = DEFAULT_WHISPER_MODEL_SIZE,
    initial_prompt: str | None = None,
    language: str | None = None,
) -> Transcript:
    """Transcribe `path` with faster-whisper, requesting word-level timestamps directly from
    Whisper. Used as-is for non-English tracks (the "whisper_native" aligner path) and as the
    source text for English tracks, which align_phrases() then gives tighter timings.

    `language` is an ISO code (e.g. "hi", "es") that pins decoding to that language; None keeps
    Whisper's own auto-detection. Pinning it matters more than it looks: measured on this project,
    auto-detection is the weak link, not decoding. Synthesized Hindi was detected as Hungarian
    (p=0.62) and Spanish as Latin (p=0.85), and each then decoded into garbage -- while the SAME
    audio with the language pinned came back correct (Spanish character-for-character exact, Hindi
    with its first sentence exact). An English control transcribed perfectly either way, which is
    what rules out "the test audio was simply unintelligible". Whisper identifies language from a
    short leading window, and sung vocals distort exactly the cues it relies on, so a real song in
    a non-English language is a plausible candidate for the same wrong turn.
    """
    device = "cuda" if torch.cuda.is_available() else "cpu"
    # int8_float32 rather than plain int8 on CPU: weights stay quantized (so memory and speed are
    # close to int8) but accumulation happens in float32, which measurably reduces the garbled
    # mishearings plain int8 produces on difficult audio. Accuracy matters more than the small
    # slowdown for a transcript the user is going to read word by word.
    compute_type = "float16" if device == "cuda" else "int8_float32"
    try:
        model = _load_whisper_model(model_size, device, compute_type)
    except Exception as exc:
        raise TranscriptionError(f"could not load whisper model {model_size!r}: {exc}") from exc

    def listen(parts: list[tuple[float, float]], language: str | None) -> tuple[list[Phrase], str]:
        segments, info = model.transcribe(
            samples,
            word_timestamps=True,
            # Whisper invents words when it is given long gaps, so it only gets the singing.
            clip_timestamps=[seconds for part in parts for seconds in part],
            # Stops one bad line from steering every line after it. Whisper's default is to feed
            # its own previous output back in as context, which on hard audio turns a single
            # mishearing into a run of them (and occasionally a repeat loop).
            condition_on_previous_text=False,
            beam_size=5,
            # The track's title and artist, which fixed a sung "Annihilate" that came out as "I'm
            # not late". With condition_on_previous_text off, Whisper only uses it for the first
            # 30 seconds. Repeating it for the whole song (`hotwords`) was measured and is worse:
            # see docs/BENCHMARKS.md.
            initial_prompt=initial_prompt,
            language=language,
        )
        phrases = [
            [
                (word.start, word.end, word.word.strip(), word.probability)
                for word in segment.words or []
            ]
            for segment in segments
        ]
        return [phrase for phrase in phrases if phrase], info.language

    try:
        samples = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
        singing = find_singing(samples)
        if not singing:
            # An instrumental or a near-silent stem: a valid empty result, not an error.
            return Transcript(language=language or ENGLISH_LANGUAGE_CODE, phrases=[])
        heard, language = listen(singing, language)
        for part in find_skipped(samples, [word[:2] for phrase in heard for word in phrase]):
            heard += listen([part], language)[0]
    except Exception as exc:
        raise TranscriptionError(f"transcription failed: {exc}") from exc

    index = count()
    return Transcript(
        language=language,
        phrases=[
            [
                Word(
                    idx=next(index),
                    text=text,
                    start_ms=int(start * 1000),
                    end_ms=int(end * 1000),
                    confidence=probability,
                )
                for start, end, text, probability in phrase
            ]
            for phrase in sorted(heard)
        ],
    )


_WAV2VEC2_BUNDLE = torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H


def _load_waveform(path: Path) -> tuple[torch.Tensor, int]:
    # soundfile reads WAV directly via libsndfile -- no FFmpeg/TorchCodec needed. align_words()
    # only ever receives guaranteed-WAV input (the M3 vocals stem, already asserted 44.1kHz
    # stereo WAV at that stage boundary, or this module's own WAV test fixtures), never the
    # arbitrary-format uploads upload_track() has to handle, so torchaudio.load()'s newer
    # TorchCodec-backed default (torchaudio >= 2.9) -- which needs a full-shared FFmpeg build not
    # present on this machine -- is more machinery than this function actually needs. Do not
    # "fix" this back to torchaudio.load() without re-checking that FFmpeg/TorchCodec
    # constraint.
    data, sample_rate = sf.read(str(path), dtype="float32", always_2d=True)
    # soundfile returns (samples, channels); the rest of this function expects torchaudio's
    # (channels, samples) convention.
    waveform = torch.from_numpy(data.T).contiguous()
    return waveform, sample_rate


# The aligner marks a word slightly after it is sung: 50 to 63 ms late on six of the seven songs in
# docs/BENCHMARKS.md. Correcting that brings the typical error from 67 ms to 40 ms.
_ALIGNER_DELAY_MS = 50
# How far outside Whisper's own timing a phrase may be found.
_PHRASE_MARGIN_MS = 500

# The CTC blank ('-') and word separator ('|') are structural, not letters. Left in, a hyphenated
# word would put the blank into the target, which forced_align() rejects.
_LETTERS = {
    label: index for index, label in enumerate(_WAV2VEC2_BUNDLE.get_labels()) if label not in "-|"
}


@dataclass(frozen=True)
class _Emission:
    """What the aligner hears in each short frame of a song."""

    log_probs: torch.Tensor  # (1, frames, labels)
    ms_per_frame: float


def _listen_for_letters(path: Path) -> _Emission:
    """Run the aligner over the whole clip in one call, which routes/tracks.py bounds by length."""
    device = "cuda" if torch.cuda.is_available() else "cpu"
    try:
        model = _load_alignment_model(device)
    except Exception as exc:
        raise AlignmentError("could not load alignment model") from exc
    try:
        waveform, sample_rate = _load_waveform(path)
    except Exception as exc:
        raise AlignmentError("could not load audio") from exc
    waveform = waveform.mean(dim=0, keepdim=True)
    if sample_rate != _WAV2VEC2_BUNDLE.sample_rate:
        waveform = F.resample(waveform, sample_rate, _WAV2VEC2_BUNDLE.sample_rate)

    with torch.inference_mode():
        emission, _ = model(waveform.to(device))
        log_probs = torch.log_softmax(emission, dim=-1)
    duration_ms = waveform.shape[1] / _WAV2VEC2_BUNDLE.sample_rate * 1000
    return _Emission(log_probs=log_probs, ms_per_frame=duration_ms / log_probs.shape[1])


def _align(
    emission: _Emission, texts: list[str], start_ms: float = 0, end_ms: float | None = None
) -> dict[int, Word]:
    """Find `texts` between two times. The result is keyed by position in `texts`, and leaves out
    words without a letter the aligner knows, such as "1979"."""
    first_frame = int(start_ms / emission.ms_per_frame)
    last_frame = None if end_ms is None else int(end_ms / emission.ms_per_frame)
    log_probs = emission.log_probs[:, first_frame:last_frame]

    letters = {
        position: known
        for position, text in enumerate(texts)
        if (known := [_LETTERS[c] for c in text.upper() if c in _LETTERS])
    }
    targets = [letter for known in letters.values() for letter in known]
    if not targets:
        return {}
    try:
        path, scores = F.forced_align(
            log_probs,
            torch.tensor([targets], dtype=torch.int32, device=log_probs.device),
            blank=0,
        )
    except Exception as exc:
        # Deliberately not interpolating exc's message: torchaudio's own exception text can embed
        # the full target token tensor, which maps 1:1 back to the lyric text via the label list --
        # that would leak transcript content through this exception even though the message looks
        # content-free at a glance. See this class's docstring (CLAUDE.md: never log raw lyrics).
        raise AlignmentError("forced alignment failed") from exc
    token_spans = F.merge_tokens(path[0], scores[0].exp())
    if len(token_spans) != len(targets):
        raise AlignmentError("alignment produced an unexpected number of token spans")

    def to_ms(frame: int) -> int:
        return max(0, int((first_frame + frame) * emission.ms_per_frame) - _ALIGNER_DELAY_MS)

    word_spans = _unflatten(token_spans, [len(known) for known in letters.values()])
    return {
        position: Word(
            idx=position,
            text=texts[position],
            start_ms=to_ms(spans[0].start),
            end_ms=to_ms(spans[-1].end),
            confidence=sum(span.score for span in spans) / len(spans),
        )
        for position, spans in zip(letters, word_spans, strict=True)
    }


def _in_order(words: list[Word]) -> list[Word]:
    """Number the words, and make sure none starts before the one in front of it."""
    ordered: list[Word] = []
    for idx, word in enumerate(words):
        start_ms = max(word.start_ms, ordered[-1].start_ms if ordered else 0)
        ordered.append(
            replace(word, idx=idx, start_ms=start_ms, end_ms=max(start_ms, word.end_ms))
        )
    return ordered


def _is_visible(text: str) -> bool:
    """False for the "♪" Whisper sometimes writes, and for stray punctuation."""
    return any(character.isalnum() for character in text)


def align_words(path: Path, text: str) -> list[Word]:
    """Time `text` (assumed correct and complete) against the audio at `path`, using the
    MIT-licensed English wav2vec2 ASR bundle. English only."""
    texts = [word for word in text.split() if _is_visible(word)]
    if not texts:
        raise AlignmentError("cannot align empty text")
    aligned = _align(_listen_for_letters(path), texts)
    if not aligned:
        raise AlignmentError("transcript contains no alignable characters")

    words: list[Word] = []
    for position, word_text in enumerate(texts):
        if position in aligned:
            words.append(aligned[position])
            continue
        # "1979" has no letters to listen for, so it goes between its neighbours.
        following = [aligned[later] for later in aligned if later > position]
        start_ms = words[-1].end_ms if words else 0
        end_ms = following[0].start_ms if following else start_ms
        words.append(
            Word(idx=position, text=word_text, start_ms=start_ms, end_ms=end_ms, confidence=0.0)
        )
    return _in_order(words)


def align_phrases(path: Path, phrases: list[list[Word]]) -> list[Word]:
    """Give Whisper's words tighter timings, one phrase at a time.

    Aligning the whole song in one go lets a missing or invented line push its neighbours away:
    5.8% of words ended up more than a second off, against 1.5% this way. Words the aligner can't
    place keep Whisper's timing.
    """
    emission = _listen_for_letters(path)
    words: list[Word] = []
    for number, phrase in enumerate(phrases):
        start_ms = phrase[0].start_ms - _PHRASE_MARGIN_MS
        end_ms = phrase[-1].end_ms + _PHRASE_MARGIN_MS
        if words:
            start_ms = max(start_ms, words[-1].end_ms)
        if number + 1 < len(phrases):
            end_ms = min(end_ms, max(phrase[-1].end_ms, phrases[number + 1][0].start_ms))
        try:
            aligned = _align(emission, [word.text for word in phrase], max(0, start_ms), end_ms)
        except AlignmentError:
            aligned = {}
        words += [
            aligned.get(position, word)
            for position, word in enumerate(phrase)
            if _is_visible(word.text)
        ]
    return _in_order(words)


def _unflatten[T](items: list[T], lengths: list[int]) -> list[list[T]]:
    result: list[list[T]] = []
    i = 0
    for length in lengths:
        result.append(items[i : i + length])
        i += length
    return result


def run_transcription_and_alignment(
    path: Path,
    model_size: str,
    initial_prompt: str | None = None,
    language: str | None = None,
) -> TranscriptionResult:
    """Orchestrates the full stage: transcribe, then align English tracks against their own
    transcript for tighter word-onset precision; non-English tracks keep Whisper's own word
    timings, since the alignment model here only covers English (see the design spec's
    licensing-blocked-multilingual-aligner scope decision).

    `language` pins decoding rather than auto-detecting (see transcribe_audio's docstring). The
    English/non-English branch below reads the language off the resulting transcript either way,
    so pinning "en" still routes to wav2vec2 and pinning anything else still routes to Whisper's
    native timings -- no special-casing needed here."""
    transcript = transcribe_audio(
        path, model_size=model_size, initial_prompt=initial_prompt, language=language
    )
    if not transcript.words:
        # Nothing was sung, so there is nothing for wav2vec2 to have changed.
        words = transcript.words
        aligner = "whisper_native"
    elif transcript.language == ENGLISH_LANGUAGE_CODE:
        words = align_phrases(path, transcript.phrases)
        aligner = "wav2vec2"
    else:
        words = transcript.words
        aligner = "whisper_native"
    return TranscriptionResult(
        text=transcript.text, language=transcript.language, aligner=aligner, words=words
    )
