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
│       ├── base.py      VideoProvider interface + error types
│       ├── mock.py      fake AI for UI work (free)
│       └── hf_space.py  real Wan 2.2 Space via gradio_client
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
| POST   | `/api/jobs`       | multipart `image` + `prompt` → `202 {job_id}` at once  |
| GET    | `/api/jobs/{id}`  | status `queued`/`running`/`done`/`failed`, error, URLs |
| GET    | `/api/jobs`       | history, newest first (`?limit=50`)                    |
| GET    | `/api/health`     | `{status, provider}`                                   |
| GET    | `/media/videos/…` | generated videos (static files)                        |
| GET    | `/media/uploads/…`| uploaded images (static files)                         |

Failed jobs carry an `error_code` (`quota_exceeded`, `provider_error`, `internal_error`)
and a user-friendly `error_message`.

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

- `mock` (default): waits `MOCK_DELAY_SECONDS`, returns a sample video. Free.
  Put `[quota]` or `[fail]` in the prompt to simulate errors.
- `hf_space`: real Wan 2.2 via `HF_SPACE_ID`. Needs `HF_TOKEN`. Uses free GPU quota (~3 runs a day).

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
