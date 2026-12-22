from __future__ import annotations

import pytest
import torchaudio

pytest.importorskip("modal")  # optional dependency

from app.modal_app import _prewarm_model_weights  # noqa: E402
from app.transcription import DEFAULT_WHISPER_MODEL_SIZE  # noqa: E402


def test_the_cloud_image_contains_the_default_whisper_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run_transcribe has no network access, so a default model missing from the image fails every
    cloud transcription. That happened when the default moved from base to medium."""
    downloaded: list[str] = []
    monkeypatch.setattr("demucs.api.Separator", lambda **kwargs: None)
    monkeypatch.setattr("faster_whisper.WhisperModel", lambda size, **_: downloaded.append(size))
    bundle_type = type(torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H)
    monkeypatch.setattr(bundle_type, "get_model", lambda self: None)

    _prewarm_model_weights()

    assert downloaded == [DEFAULT_WHISPER_MODEL_SIZE]
