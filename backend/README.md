# Zuri_V backend

FastAPI service that turns an image + motion prompt into a short video.
Generation takes minutes, so it runs as a **background job** that the frontend polls.

## Structure

```
backend/
├── app/
│   ├── main.py          routes, CORS, static files
│   ├── jobs.py          background job runner (one generation at a time)
│   ├── db.py            SQLite job history
│   ├── schemas.py       response shapes (shown on /docs)
│   ├── config.py        settings from environment variables
│   ├── assets/          sample video for the mock provider
│   └── providers/       swappable AI services
│       ├── base.py      VideoProvider interface, capabilities, error types
│       ├── mock.py      fake AI for UI work (free)
│       ├── hf_space.py  Wan 2.2 Space via gradio_client (free quota)
│       └── xai.py       Grok Imagine via xAI's paid API
├── scripts/
│   ├── generate_once.py    Phase 1 standalone test
│   └── deploy_space.py     upload to the Hugging Face Space
├── space/README.md      the Space's README (config header for Hugging Face)
├── Dockerfile           container the Space builds and runs
├── tests/               pytest suite (runs on the mock provider)
└── data/                created at runtime: zuri.db, uploads/, videos/ (git-ignored)
```

## API

| Method | Path              | What it does                                           |
| ------ | ----------------- | ------------------------------------------------------ |
| POST   | `/api/jobs`       | multipart `image`, `prompt`, optional `duration_seconds`, `seed`, `quality` → `202 {job_id}` |
| GET    | `/api/jobs/{id}`  | status `queued`/`running`/`done`/`failed`, progress, cost, error, URLs |
| GET    | `/api/jobs`       | history, newest first (`?limit=50`)                    |
| GET    | `/api/health`     | `{status, provider, capabilities}`                     |
| GET    | `/media/videos/…` | generated videos (static files)                        |
| GET    | `/media/uploads/…`| uploaded images (static files)                         |

`capabilities` tells the frontend what the active provider supports (length range, seed,
audio, quality options, how it's charged). `POST /api/jobs` validates against it.

Failed jobs carry an `error_code` (`quota_exceeded`, `content_blocked`, `provider_error`,
`internal_error`) and a user-friendly `error_message`.

## Run locally

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 7860
```

Open http://localhost:7860/docs. Settings come from the repo-root `.env` (see `.env.example`).

### Providers

Set `AI_PROVIDER` in `.env`:

| Provider   | Length  | Audio | Cost                          | Needs        |
| ---------- | ------- | ----- | ----------------------------- | ------------ |
| `mock`     | 1–15 s  | no    | free (sample clip)            | nothing      |
| `hf_space` | 1–5 s   | no    | free, a few videos a day      | `HF_TOKEN`   |
| `xai`      | 1–15 s  | yes   | $0.02/s (720p) or $0.08/s (1080p) | `XAI_API_KEY` |

- `mock`: put `[quota]`, `[blocked]` or `[fail]` in the prompt to simulate errors.
- `xai`: Grok Imagine Video 1.5 (Draft = `-lite` at 720p, Best = full model at 1080p).
  Prices from https://docs.grok.com/docs/models. The real cost of each video is recorded.
  **The key spends money: run it locally only, don't deploy a public site with it.**

## Tests

```powershell
python -m pytest
```

## Deploy

See [docs/DEPLOY.md](../docs/DEPLOY.md).

## Storage on free Hugging Face Spaces

Free Spaces have no persistent disk: the SQLite history, uploads and videos are
**wiped whenever the Space restarts or goes to sleep**. That's fine for a demo.
For permanent history you'd need persistent storage (paid) or an external database.
