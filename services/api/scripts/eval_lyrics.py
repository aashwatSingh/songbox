"""Measures the lyrics a listener actually gets: which words are right, and when they light up.

Not a test -- run manually, and paste its real output into docs/BENCHMARKS.md:

    python scripts/eval_lyrics.py [song number ...]

eval_alignment.py times lyrics that are already known to be correct. This runs the whole path of an
upload (separate, transcribe, align) on the seven English JamendoLyrics songs whose license allows
derived work, and compares the result with their hand-made lyrics. It downloads only those songs,
deletes everything made from their audio, and prints only totals.
"""

from __future__ import annotations

import json
import re
import shutil
import statistics
import sys
from pathlib import Path
from typing import Any

from huggingface_hub import hf_hub_download

from app.separation import separate_audio
from app.transcription import (
    DEFAULT_WHISPER_MODEL_SIZE,
    Word,
    run_transcription_and_alignment,
)

DATASET = "jamendolyrics/jamendolyrics"


def load_songs() -> list[dict[str, Any]]:
    rows = Path(hf_hub_download(DATASET, "metadata.jsonl", repo_type="dataset")).read_text("utf-8")
    songs = [json.loads(row) for row in rows.splitlines()]
    return [s for s in songs if s["language"] == "en" and "ND" not in s["license_type"]]


def transcribe_song(song: dict[str, Any]) -> list[Word]:
    source = Path(hf_hub_download(DATASET, song["file_name"], repo_type="dataset"))
    stems = separate_audio(source)
    try:
        return run_transcription_and_alignment(
            stems["vocals"],
            model_size=DEFAULT_WHISPER_MODEL_SIZE,
            initial_prompt=f"{song['title']}, {song['artist']}",
        ).words
    finally:
        shutil.rmtree(stems["vocals"].parent)


def compare(heard: list[Word], song: dict[str, Any]) -> tuple[dict[str, int], list[float]]:
    """Match the two word lists with the fewest edits. Returns counts, and how late each correct
    word is in milliseconds."""

    def normalize(text: str) -> str:
        return re.sub(r"[^a-z0-9']", "", text.lower().replace("’", "'")).strip("'")

    ours = [(text, w.start_ms) for w in heard if (text := normalize(w.text))]
    truth = [(text, w["start"] * 1000) for w in song["words"] if (text := normalize(w["text"]))]

    edits = [
        [i + j if not (i and j) else 0 for j in range(len(ours) + 1)] for i in range(len(truth) + 1)
    ]
    for i, (true_text, _) in enumerate(truth, start=1):
        for j, (our_text, _) in enumerate(ours, start=1):
            edits[i][j] = min(
                edits[i - 1][j - 1] + (true_text != our_text),
                edits[i - 1][j] + 1,
                edits[i][j - 1] + 1,
            )

    counts = {"words": len(truth), "wrong": 0, "missing": 0, "invented": 0}
    late_ms: list[float] = []
    i, j = len(truth), len(ours)
    while i or j:
        same = bool(i and j) and truth[i - 1][0] == ours[j - 1][0]
        if i and j and edits[i][j] == edits[i - 1][j - 1] + (not same):
            i, j = i - 1, j - 1
            if same:
                late_ms.append(ours[j][1] - truth[i][1])
            else:
                counts["wrong"] += 1
        elif i and edits[i][j] == edits[i - 1][j] + 1:
            i -= 1
            counts["missing"] += 1
        else:
            j -= 1
            counts["invented"] += 1
    return counts, late_ms


def report(name: str, counts: dict[str, int], late_ms: list[float]) -> None:
    errors = {kind: counts[kind] / counts["words"] for kind in ("wrong", "missing", "invented")}
    off_by = [abs(ms) for ms in late_ms]
    print(
        f"{name}: n={counts['words']} words, errors={sum(errors.values()):.1%} "
        f"(wrong={errors['wrong']:.1%}, missing={errors['missing']:.1%}, "
        f"invented={errors['invented']:.1%}), "
        f"median timing error={statistics.median(off_by):.0f}ms, "
        f"more than 1s off={sum(ms > 1000 for ms in off_by) / len(off_by):.1%}",
        flush=True,
    )


def main(chosen: list[int]) -> None:
    total = {"words": 0, "wrong": 0, "missing": 0, "invented": 0}
    all_late_ms: list[float] = []
    for number, song in enumerate(load_songs()):
        if chosen and number not in chosen:
            continue
        counts, late_ms = compare(transcribe_song(song), song)
        report(f"song {number} ({song['genre']})", counts, late_ms)
        total = {kind: total[kind] + counts[kind] for kind in total}
        all_late_ms += late_ms
    report("all", total, all_late_ms)


if __name__ == "__main__":
    main([int(argument) for argument in sys.argv[1:]])
