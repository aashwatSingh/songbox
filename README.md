# SongBox

A karaoke-generation platform: upload a track, and it gets rights-checked, split into stems
(vocals/drums/bass/other), transcribed and word-aligned, and turned into a synced karaoke player
with pitch guide, key/tempo control, and live mic scoring.

Built end to end — rights gate, GPU inference pipeline, real authentication, and a browser player —
as a from-scratch full-stack project.

![The SongBox player: the current word lit up in orange, with the singer's pitch and the playback controls below](.github/images/screenshot.jpg)

The song in the picture is made-up test data.

## What it does

1. **Upload** an audio file with a statement that you hold the rights. The website covers your own
   recordings; the API also accepts public-domain and Creative Commons audio.
2. **Rights gate**: Chromaprint fingerprinting + AcoustID lookup pass the track or hold it for
   review. Only an admin can approve a held track, and nothing reaches a GPU without a pass.
3. **Source separation** (Demucs) splits the track into vocals/drums/bass/other stems.
4. **Transcription + forced alignment** (Whisper on the isolated vocal stem, wav2vec2 alignment)
   produces word-level timestamps.
5. **Pitch + structure extraction** (CREPE, beat/section detection) builds the pitch guide.
6. **Player**: synced word-highlighted lyrics, a pitch-lane visualization, an independent
   per-stem mixer, key/tempo transposition, and live microphone pitch scoring against the
   original vocal's contour.

## Architecture

```
Next.js (App Router)  ──────────  FastAPI API
                                       │  rights gate: PASS only
                                Object storage (MinIO / S3-compatible)
                                       │
                                GPU pipeline, swappable backend
                                  local (dev) ──or── Modal (cloud, sandboxed)
                                  Demucs → Whisper+wav2vec2 → CREPE → package
                                       │
                                Postgres (RLS-enforced multi-tenancy) + Redis (rate limiting)
```

- **Multi-tenant by construction**: every table carries `tenant_id`, enforced by Postgres row-level
  security, not just application-layer filtering — verified by tests that a signed-up user
  genuinely cannot see another tenant's tracks, and that the RLS-restricted database role has no
  grant on the identity tables at all.
- **Real authentication**: email + password with Argon2id hashing, DB-backed opaque session
  cookies (not JWT — see [`docs/adr/0002-authentication-model.md`](docs/adr/0002-authentication-model.md)
  for why), per-request session revocation on logout.
- **Swappable GPU backend**: the same pipeline code runs against a local CUDA GPU in dev or a
  sandboxed Modal deployment in "production" mode. Three of the four cloud steps run with network
  access blocked, tested against the real deployment. Source separation can't, because Modal needs
  the network to return its large output (see
  [`docs/adr/0001-gpu-backend-abstraction.md`](docs/adr/0001-gpu-backend-abstraction.md)).
- **No `yt-dlp`, no "paste a link"**: every track enters the system through an explicit upload +
  attestation, never a remote-fetch-from-a-third-party-platform path. This is a hard project
  invariant, not a missing feature.

## Tech stack

**Frontend** — Next.js 16 (App Router, Turbopack) · TypeScript · Tailwind CSS 4 · Web Audio API ·
`@soundtouchjs/audio-worklet` for real-time pitch/tempo shifting

**Backend** — FastAPI · SQLAlchemy 2.0 · Alembic · Postgres (row-level security) · Redis
(rate limiting) · MinIO (S3-compatible object storage) · Argon2id password hashing

**ML pipeline** — Demucs (source separation) · faster-whisper + wav2vec2 (transcription/alignment)
· torchcrepe (pitch tracking) · Chromaprint/AcoustID (audio fingerprinting)

**Infra** — Modal (sandboxed serverless GPU) · Docker Compose (local dev stack) · GitHub Actions CI

## Status

All 8 planned milestones (M0–M8) are complete: rights gate, hardened ingest, source separation,
transcription + alignment, pitch + structure extraction, the full player (mixer, transposition,
live mic scoring), retention/takedown, and real authentication.

**249 backend tests** and 32 frontend tests. Two of the backend tests are skipped
unless you opt in, because they make real, billable calls to Modal to check that its network block
works. `ruff` and `mypy --strict` are clean.

Full build history — every milestone's design spec, implementation plan, and status — lives in
[`docs/`](docs), including two full reviews that each found and fixed security issues.

**Known, honestly-tracked gaps** (see [`docs/STATUS.md`](docs/STATUS.md) for the full list):
licensed music has a place in the schema, but there is no way to add a license yet; lyrics
still have mistakes (18.4% of words are wrong, missing or invented on seven test songs, see
[`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)); live mic-bleed survival
has never been tested against a real microphone/speaker setup; no production hosting is configured
yet (this runs locally via Docker Compose).

## Running it locally

Requires Docker, Python 3.12, Node 22, and an ffmpeg build that includes chromaprint
(`ffmpeg -muxers` should list it).

```bash
# 1. Start Postgres, Redis, and MinIO
docker compose up -d

# 2. Apply database migrations
cd services/api
pip install -e ".[dev]" -c constraints.txt
python -m alembic upgrade head

# 3. Add your settings, then start the API
cp .env.example .env
python -m uvicorn app.main:app --port 8000 --env-file .env

# 4. In a second terminal, start the frontend
cd apps/web
npm install
npm run dev
```

Then visit `http://localhost:3000`, sign up, and upload a track. The first track downloads the AI
models, so it takes longer.

Every upload is held for review until `.env` has one of these:

- `ACOUSTID_API_KEY`, a free key that lets the gate check fingerprints.
- `SONGBOX_PERSONAL_MODE=1`, which turns the gate's holds off. Only for a computer that nobody else
  uses.

### Reviewing held uploads

Set `ADMIN_API_KEY` in `.env`, then list the held tracks and approve or reject one:

```bash
curl -H "X-Admin-Key: $ADMIN_API_KEY" http://localhost:8000/admin/review-queue
```

```bash
curl -X POST -H "X-Admin-Key: $ADMIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"approve": true}' http://localhost:8000/admin/review-queue/$TRACK_ID/resolve
```

## Project layout

```
apps/web/          Next.js frontend
services/api/       FastAPI backend (app/, alembic/, tests/)
docs/                design specs, implementation plans, ADRs, status log
config/              GPU cost tracking
scripts/             local dev/demo tooling
```

Built with [Claude Code](https://claude.com/claude-code).
