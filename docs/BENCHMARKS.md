# Benchmarks

Real, measured numbers only. `TODO: unmeasured` for anything not actually run — never a
plausible-looking placeholder (per `CLAUDE.md`).

## M3: Source separation (Demucs)

Measured on: 2026-08-21, on this dev machine, via `services/api/scripts/benchmark_separation.py`
against a synthetic 3-minute 440Hz tone (not real music — no rights clearance needed to run or
share this number). Each model's numbers below are the **median of 3 runs**, run in isolation
(nothing else running concurrently on the machine) to avoid the noise a single one-shot run under
system contention produces — see the git history of this file for what that noise looked like.

This machine DOES have a GPU (NVIDIA GeForce RTX 4060 Laptop, confirmed via `nvidia-smi`). What's
actually missing is a CUDA-enabled torch build — only the CPU-only torch wheel (`torch
2.13.0+cpu`) is installed. `docs/PLAN.md`'s Task 2 Step 2 documents installing the CUDA build via
`--index-url https://download.pytorch.org/whl/cu121`; nobody has run that on this branch yet, so
these numbers are CPU-only, not "no GPU available."

| Model | Wall clock (3min input, median of 3) | Realtime factor | Peak GPU memory |
|---|---|---|---|
| `htdemucs` | 60.6s | 2.97x | `TODO: unmeasured` (CUDA torch build not installed) |
| `htdemucs_ft` | 252.9s | 0.71x | `TODO: unmeasured` (CUDA torch build not installed) |

Individual runs behind the medians above (`python scripts/benchmark_separation.py <model>`,
run in isolation — nothing else on the machine at the same time):

- `htdemucs`: 56.8s (3.17x), 60.6s (2.97x), 78.4s (2.29x)
- `htdemucs_ft`: 252.9s (0.71x), 267.8s (0.67x), 239.0s (0.75x)

GPU numbers: `TODO: unmeasured`. The design spec's point for this table was comparing against the
original "~1-2x realtime on GPU" claim; a CPU-only run cannot make that comparison, so this is
called out explicitly rather than silently omitted.

Each timed run includes `Separator` construction (model weight load off disk), not inference
alone — this matches the real per-request cost of `POST /tracks/{id}/separate`, which also builds
a fresh `Separator` per call, so the realtime factor above is an honest request-level number
rather than a pure-inference one.

Quality comparison between `htdemucs` and `htdemucs_ft`: `TODO: unmeasured` — needs a real
listening test with real songs and human judgment, out of scope for M3 (see
`docs/superpowers/specs/2026-08-21-source-separation-design.md`).

Note: this is measured against the `local` CPU backend (this dev machine), not the eventual
Modal/RunPod production backend — per `docs/adr/0001-gpu-backend-abstraction.md`, production
cost/speed figures are `TODO: unmeasured` until that backend exists in M7.

## M4: Alignment engine (Whisper + wav2vec2)

Measured on: 2026-08-22, on this dev machine (CPU-only — same `torch 2.13.0+cpu` build as M3's
table above), via the real command:

```
cd services/api
python scripts/eval_alignment.py base
```

against **JamendoLyrics Multi-Lang** (`jamendolyrics/jamendolyrics` on Hugging Face) — a
Creative-Commons benchmark with manually annotated word-level timings covering English, German,
French, and Spanish. Wall clock: approximately **2h49m** (process start 18:36:17, final output
flush 21:25:43, from the redirected stdout/stderr log timestamps) — run to completion, no subset
of the dataset and no early stop, per the design spec's warning about what happened when M3's
benchmark was measured under time pressure instead.

**Rights note (binding, not optional):** most JamendoLyrics tracks are CC BY-NC-ND / CC BY-NC-SA,
not rights-clean for this product's own Lane C — see `docs/superpowers/specs/2026-08-21-alignment-
engine-design.md`'s licensing correction. `scripts/eval_alignment.py` calls `load_dataset(...)`
first, which downloads the **full dataset snapshot** into the local Hugging Face cache — all 79
tracks, including all 39 ND-licensed ones (confirmed: ~393MB sits in the HF cache after a run).
The ND check happens before any *processing* of a track's audio, not before it's downloaded: any
row whose `license_type` contains `"ND"` is skipped before separation, transcription, or alignment
ever run on it, so no derivative work is ever created from ND-licensed audio, which is what ND
actually forbids. Only a per-track *working copy* — the file copied out to a `songbox-eval-*` temp
directory for processing — is ephemeral, deleted immediately after that track is scored, inside a
`finally` block. Only the aggregate numbers below were ever committed — no per-track derived file,
from this dataset or otherwise.

Exact literal printed output:

```
Scored 40 tracks, skipped 39 ND-licensed tracks.

=== Aligned (wav2vec2 forced alignment against reference lyrics, English only) ===
  en: n=2188 words, median error=68.2ms, within 50ms=37.2%

=== Whisper-native (whisper_model_size='base', matched against reference via difflib) ===
  de: n=505 words, median error=124.4ms, within 50ms=18.2%
  en: n=1268 words, median error=95.3ms, within 50ms=31.2%
  es: n=1988 words, median error=137.2ms, within 50ms=18.8%
  fr: n=1955 words, median error=135.6ms, within 50ms=16.2%
  mean match rate across tracks: 50.8%
```

| Path | Language | n (words) | Median onset error | Within 50ms |
|---|---|---|---|---|
| Aligned (wav2vec2 forced alignment) | en | 2188 | 68.2ms | 37.2% |
| Whisper-native | de | 505 | 124.4ms | 18.2% |
| Whisper-native | en | 1268 | 95.3ms | 31.2% |
| Whisper-native | es | 1988 | 137.2ms | 18.8% |
| Whisper-native | fr | 1955 | 135.6ms | 16.2% |

Whisper-native mean match rate across tracks (difflib reconciliation of predicted vs. reference
words before scoring, so a low match rate can't hide inside an artificially good onset number):
**50.8%**.

**Against `docs/PLAN.md`'s M4 acceptance criterion** ("measured word-onset error is within ±50ms
median"): the primary, production-relevant number — aligned English, 68.2ms median, 37.2% within
50ms — does **not** meet that bar. This is the real, measured result against the real target; see
`docs/STATUS.md`'s M4a entry for how this is being carried forward.

Non-English languages were scored only through the whisper-native path (`align_words()` is not run
for them — see the script's docstring), since forced alignment against a non-English reference
requires a multilingual aligner, which is license-blocked for this commercial product per the
design spec (`torchaudio.pipelines.MMS_FA` is CC-BY-NC 4.0, non-commercial only). No language
produced zero scored words, so no cell above is `TODO: unmeasured`.

This is measured against the `local` CPU backend, same caveat as M3's table: not representative of
eventual Modal/RunPod production timing, which is `TODO: unmeasured` until M7.

## Lyrics fix: hearing the whole song

Measured on: 2026-12-22, on a 4-core cloud machine without a GPU, on the seven English JamendoLyrics
songs from the table above (same songs, same 2,188 words). Whisper `medium`.

What a listener gets, start to finish (`python scripts/eval_lyrics.py`):

```
before: n=2188 words, errors=23.4% (wrong=8.5%, missing=13.3%, invented=1.6%), median timing error=65ms, more than 1s off=5.4%
after: n=2188 words, errors=18.4% (wrong=12.2%, missing=3.7%, invented=2.6%), median timing error=38ms, more than 1s off=1.0%
```

These two lines were scored from saved transcripts of the old and new code. Every one of the seven
songs improved. The hardest one (rock) went from 78% errors to 60%, so some
songs still come out badly.

M4's own test, which times lyrics that are already known to be correct, on the same songs:

```
  en: n=2188 words, median error=40.4ms, within 50ms=58.5%
```

That meets the ±50ms goal M4 missed. The same machine gave 66.8ms and 37.8% before the change, close
to the 68.2ms and 37.2% recorded in M4.

What changed, and what each part did:

| Change | Measured effect |
|---|---|
| Find the singing by loudness; use the speech detector only to spot instrumentals | On three songs, missing words 18.8% to 3.1%. On the rock song the speech detector had dropped 59% of the sung words, and Whisper then took it for Korean |
| Ask again for loud stretches that came back without words | All errors 21.1% to 18.8%. Whisper had skipped a 30-second stretch of one song |
| Align one phrase at a time, not the whole song at once | Words more than 1s off: 5.8% to 1.5% |
| Move aligned words 50ms earlier | Median timing error 69ms to 40ms |
| Keep words without letters, such as "1979" | They used to be deleted from the lyrics |

The 50ms was chosen on these same seven songs. As a check, a correction worked out from six songs and
tested on the seventh, for each song in turn, gave a median of 41.5ms.

Tried and not used:

- Repeating the title and artist for the whole song (`hotwords`): more errors (37.6% to 53.5% on two
  songs).
- Whisper `large-v3`: no better on two songs (37.4% against 37.6%), and slower.
- Whisper `large-v3-turbo`: 19.8% errors against 21.1% for `medium` before the retry was added, and 2
  to 4 times faster, but worse on the rock and pop songs. Worth another look if speed matters more.

Not measured: speed on a GPU (Whisper now hears more of each song, so it can take longer), and any
language other than English.

## M5: Pitch extraction (torchcrepe)

Measured on: 2026-08-23, on this dev machine (CPU-only — same `torch 2.13.0+cpu` build as M3/M4's
tables above; `torch.cuda.is_available()` returns `False`), via the real commands:

```
cd services/api
python scripts/benchmark_pitch.py tiny
python scripts/benchmark_pitch.py full
```

against a synthetic 3-minute 220Hz sine tone generated by `ffmpeg` at 44.1kHz stereo (not real
singing — no rights clearance needed to run or share this number; see the script's own docstring).
This measures `app.packaging.extract_pitch`'s wall-clock speed only, not pitch accuracy, since a
sine tone has no meaningful pitch-detection ground truth beyond "constant 220Hz."

Exact literal printed output:

```
model=tiny
  input duration: 180s
  wall clock: 31.6s
  realtime factor: 5.69x
  frames produced: 18001

model=full
  input duration: 180s
  wall clock: 587.2s
  realtime factor: 0.31x
  frames produced: 18001
```

| Model | Wall clock (3min input) | Realtime factor | Frames produced |
|---|---|---|---|
| `tiny` | 31.6s | 5.69x | 18001 |
| `full` | 587.2s | 0.31x | 18001 |

Each is a single run, not a median of several like M3's table — noted here rather than silently
presented as more rigorous than it is. `tiny` runs well faster than realtime on CPU (5.69x); `full`
runs at less than a third of realtime (0.31x) on this CPU-only build, consistent with `full` being
the much larger of torchcrepe's two published model sizes. This is the basis for Task 3's default
of `tiny` for `POST /tracks/{id}/package`, with `full` available as an explicit, slower opt-in.

Pitch **accuracy** against real singing: `TODO: unmeasured`. No ground-truth vocal pitch dataset
(e.g., labeled monophonic singing with known f0 contours) is in scope for this milestone — this
section measures speed only, matching this project's discipline of never writing a
plausible-looking number that wasn't actually measured.

This is measured against the `local` CPU backend, same caveat as M3/M4's tables: not representative
of eventual Modal/RunPod production timing, which is `TODO: unmeasured` until M7.

## M6c: Pitch detection (YIN AudioWorklet)

Measured on: 2026-08-27, in a real live browser session (`javascript_tool` against a running
`AudioContext`), via the method in `docs/superpowers/plans/2026-08-27-live-mic-scoring.md`'s Task 1
Step 2: an `OscillatorNode` set to a known frequency is connected into the worklet
(`pitch-detector`, registered from `apps/web/public/pitch-worklet.js`) in place of a mic source, run
for long enough to collect several readings, and the settled readings' `hz` values (the first few
skipped while the ring buffer is still filling) are averaged.

| Test signal | Measured avgHz |
|---|---|
| 440Hz oscillator | ≈440.02 |
| 220Hz oscillator | ≈220.00 |

Both numbers were independently reproduced twice — once by Task 1's implementer during its own live
verification, and again by the task reviewer's independent re-run against the same method — with no
octave error (YIN's well-known failure mode, which would show up as ≈880 or ≈220 for the 440Hz case)
in either run.

**What this measures, and what it does not:** this is the worklet's algorithmic accuracy against a
clean, single-frequency synthetic signal with no noise, no harmonics beyond the oscillator's own,
and no backing-track bleed — the easy case for a YIN-family detector, and it says nothing about
real-world vocal pitch-tracking accuracy (a singing voice has vibrato, formants, and breath noise no
oscillator has) or about bleed survival (`docs/PLAN.md` open question 3, `apps/web/lib/
micScoring.ts`'s calibration/RMS-floor-gate mechanism). Both remain `TODO: unmeasured` — closing
them needs a real human voice and, for bleed, a real room with real speakers and a real microphone,
per this milestone's design spec and `docs/STATUS.md`'s M6c entry.

## M7c: Cloud GPU backend (Modal), real cost-per-track

Measured on: 2026-08-30, against the real deployed `songbox-gpu` Modal app (`services/api/app/
modal_app.py`), GPU type `A10` ($0.000306/second per `modal.com/pricing`, recorded in
`config/gpu_costs.yaml`). This is the first real measurement of production GPU cost this project
has ever had — every prior milestone's timing numbers (M3/M4/M5/M6c above) were measured against
the `local` CPU backend and explicitly marked not representative of Modal/RunPod production timing.

**Real, measured durations** (a single 3-second synthetic sine-tone test track, full pipeline via
`GPU_BACKEND=modal`):

| Stage | Duration | Real output |
|---|---|---|
| `/separate` | 13.8s | 4 real stems (vocals/drums/bass/other) |
| `/transcribe` | 8.9s | `language=en` (real faster-whisper + wav2vec2 output) |
| `/package` | 21.1s | `tempo_bpm=139.67` (real torchcrepe + librosa output) |

**Cost for that one full-pipeline run:** (13.8 + 8.9 + 21.1) × $0.000306/s ≈ **$0.0134**. This is
derived from real per-request wall-clock duration × Modal's real published price-per-second, not
read off Modal's own billing dashboard — a floor, not the exact bill, since it excludes container
startup/idle-shutdown time Modal actually charges for. The durations themselves are real request
wall-clock (`time.monotonic()` around each HTTP call), not isolated GPU-compute time — network/API
overhead is included, not subtracted out.

**Light load test** (narrower than the approved scope's "3-5 real concurrent jobs through the full
pipeline" — what actually ran was 4 concurrent `/separate` calls only, not the full pipeline per
job; `/package`'s payload-size fix, below, means the full pipeline is worth re-running under real
concurrency too, not just `/separate` alone): 4 concurrent `/separate` calls against 4 distinct
synthetic tracks, all succeeded (200). Individual durations: 9.5s, 4.3s, 5.8s, 2.5s (sum: 22.1s of
summed request duration, cost ≈ $0.0068 for this batch) — but the whole batch's **wall-clock** was
only 9.5s, matching the single slowest job rather than the sum of all four. This is real, direct
evidence of genuine concurrency: Modal's containers run independently in parallel, unlike the
`local` backend's single process-wide lock, which serializes every job onto one machine.

**What this measures, and what it does not:** these numbers are for a 3-second synthetic test
tone, not a real multi-minute song — Demucs/Whisper/CREPE processing time scales with track
length, so this is not a representative "cost per real track" figure, and this document will not
claim one until a real multi-minute track is actually measured. What these numbers *do* establish,
for the first time with real data: the pipeline genuinely works end-to-end on Modal's
infrastructure, genuinely runs multiple jobs in parallel, and costs a small fraction of a cent per
GPU-second — closing `docs/PLAN.md` open question 4's "cost per track" question is now blocked
only on running a real-length track through this same real deployment, not on any remaining
engineering work.

**A real architectural finding from this validation pass, not a hypothetical:** `run_separate`
cannot use `block_network=True` the way the other three pipeline functions do. Its return value
(four full-length audio stems) routinely exceeds Modal's real, documented 2 MiB inline-payload
threshold, and payloads above that threshold are transported through Modal's own blob-storage
backend — from inside the function's container, which `block_network=True` blocks (confirmed by a
real failed deploy: a genuine `ClientConnectorDNSError` reaching
`modal-blobs.s3-accelerate.amazonaws.com` from inside the container, not from `separate_audio()`'s
own code, which never makes a network call of its own). `run_transcribe`/`run_realign` return
small structured data well under 2 MiB and keep `block_network=True`. See `app/modal_app.py`'s
comment on `run_separate` for the full account.

**A second, near-identical finding caught by final review, not by the original validation run:**
`run_package`'s own return value (a full pitch contour, one frame per 10ms of track) crosses the
same 2 MiB threshold at this project's own 12-minute `MAX_DURATION_SECONDS` cap — real, measured
size: **2.67 MiB** at 72,000 frames, using the exact `PackageResult` dataclass `build_package()`
already returns. The 3-second synthetic test track (300 frames) could never surface this. Unlike
`run_separate`, this one was fixed rather than conceded: struct-packing the same pitch data as
three parallel byte arrays (`time_ms` as `uint32`, `hz`/`confidence` as `float32`, `NaN` standing
in for `hz=None`) instead of a `list[PitchFrame]` of dataclass instances measured at **0.83 MiB**
for the same 12-minute track — comfortable margin under the threshold. `run_package` keeps
`block_network=True`; `gpu_backend.py`'s `_run_package_modal` unpacks the compact format back into
a real `PackageResult` before returning it to the route handler, so no other caller in the
codebase is aware the wire format ever changed — true of the *shape* (every other caller still
sees a `list[PitchFrame]`), but not exactly true of the *values*: `float32` is lossy versus
`build_package()`'s native `float64`, so e.g. a confidence of `0.9` round-trips as
`0.8999999761581421`. Musically irrelevant (confirmed identical to 6 decimal places across the
real pre/post-fix runs above), but a real, measurable precision loss.
