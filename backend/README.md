# Zuri_V backend

FastAPI service that turns an image + motion prompt into a short video, or edits an image from a
text instruction. Both run as **background jobs** that the frontend polls.

## Structure

```
backend/
├── app/
│   ├── main.py          routes, CORS, static files
│   ├── jobs.py          background job runner (one generation at a time)
│   ├── characters.py    characters: training photos by shot, captions, ZIP download
│   ├── uploads.py       checks and saves uploaded images
│   ├── db.py            SQLite job history and characters
│   ├── schemas.py       response shapes (shown on /docs)
│   ├── config.py        settings from environment variables
│   ├── assets/          sample video for the mock provider
│   └── providers/       swappable AI services
│       ├── base.py      VideoProvider and ImageEditor interfaces, capabilities, error types
│       ├── mock.py      fake AI for UI work (free)
│       ├── hf_space.py  Wan 2.2 (videos) and Qwen-Image-Edit (edits) Spaces via gradio_client (free quota)
│       └── xai.py       Grok Imagine via xAI's paid API (videos and image edits)
├── scripts/
│   ├── generate_once.py    Phase 1 standalone test
│   └── deploy_space.py     upload to the Hugging Face Space
├── space/README.md      the Space's README (config header for Hugging Face)
├── Dockerfile           container the Space builds and runs
├── tests/               pytest suite (runs on the mock provider)
└── data/                created at runtime: zuri.db, uploads/, videos/, edits/, characters/ (git-ignored)
```

## API

| Method | Path              | What it does                                           |
| ------ | ----------------- | ------------------------------------------------------ |
| POST   | `/api/jobs`       | multipart `image`, `prompt`, optional `provider`, `duration_seconds`, `seed`, `quality` → `202 {job_id}` |
| POST   | `/api/edits`      | multipart `image`, `prompt`, optional `provider`, `seed`, `quality` → `202 {job_id}` (an image-edit job) |
| GET    | `/api/jobs/{id}`  | status `queued`/`running`/`done`/`failed`, `kind` (`video`/`image`), progress, cost, error, URLs |
| GET    | `/api/jobs`       | history, newest first: `?limit=50`, `kind=video\|image`, `starred=true`, `q=search`, `before=<created_at>` for the next page |
| PATCH  | `/api/jobs/{id}`  | JSON `{title, starred}` (send only what changes; a blank title removes it) |
| DELETE | `/api/jobs/{id}`  | delete a finished job and its files → `204` (`409` while it's still running) |
| POST   | `/api/jobs/delete`| JSON `{ids: [...]}` → `{deleted, skipped}` (unfinished or unknown ids are skipped) |
| POST   | `/api/jobs/{id}/upscale` | bigger, sharper copy of a finished image or video (videos up to ~5 s) → `202 {job_id}` |
| POST   | `/api/jobs/{id}/smooth`  | double the frame rate (up to 60 fps), on this server → `202 {job_id}` |
| POST   | `/api/jobs/{id}/extend`  | JSON `{prompt, duration_seconds?}`: next clip from the last frame, joined on → `202 {job_id}` |
| POST   | `/api/replacements` | Replace character: multipart `video` (MP4/MOV/WebM), `image` (ONE character photo), `duration_seconds` (2–20), optional `start_seconds`, `mode` (`swap`\|`motion`), `quality` (`low`\|`medium`), `character_id` or `consent=true` → `202 {job_id}`. Only the chosen seconds are kept; the GPU quota is checked first |
| GET    | `/api/characters` | `{shots, characters}`: the shot list, and every character with its photos |
| POST   | `/api/characters` | JSON `{name, kind, consent}`, `kind` = `original`\|`person` (a person needs `consent: true`) |
| PATCH, DELETE | `/api/characters/{id}` | rename or set `main_photo_id`; delete it with its photos |
| POST   | `/api/characters/{id}/photos` | multipart `image`, `shot`, optional `note`; the photo is turned upright, shrunk to 2048 px and loses its metadata |
| PATCH, DELETE | `/api/characters/{id}/photos/{photo_id}` | change its `shot` or `note`; delete it |
| GET    | `/api/characters/{id}/training-set` | ZIP of the photos with a caption `.txt` each |
| GET    | `/api/usage`      | per provider: free GPU quota left (`hf_space`), spending today/this month and credit left (`xai`) |
| GET    | `/api/health`     | `{status, provider, providers: [{id, label, capabilities, image_edit}]}` |
| GET    | `/media/videos/…` | generated videos (static files)                        |
| GET    | `/media/uploads/…`| uploaded images (static files)                         |
| GET    | `/media/edits/…`  | edited images (static files)                           |
| GET    | `/media/characters/…` | character photos (static files)                    |

`providers` lists every AI service on offer (the default, `provider`, first); the UI shows them
in its Model menu. Each one's `capabilities` says what it supports (length range, seed, audio,
quality options, how it's charged), and `POST /api/jobs` checks a request against the provider
it names (or the default). `image_edit` does the same for image editing, or is `null` when that
provider can't edit images.

Deleting removes a job's files and hides it, but keeps its database row, so spending totals in
`/api/usage` stay correct.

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

Every provider that's set up is offered, and you switch between them in the UI's Model menu:
`mock` always, `hf_space` when `HF_TOKEN` is set, `xai` when `XAI_API_KEY` is set. `AI_PROVIDER`
in `.env` picks the default. To offer only some, list them: `PROVIDERS=mock,xai`.

| Provider   | Length  | Audio | Cost                          | Image edits | Needs        |
| ---------- | ------- | ----- | ----------------------------- | ----------- | ------------ |
| `mock`     | 1–15 s  | no    | free (sample clip)            | free (image returned unchanged) | nothing |
| `hf_space` | 1–5 s   | no    | free, a few videos a day      | free (Qwen Image Edit, same quota) | `HF_TOKEN` |
| `xai`      | 1–15 s  | yes   | $0.02/s (720p) or $0.08/s (1080p) | $0.02 (Standard) or $0.04 (Best) per image | `XAI_API_KEY` |

- `mock`: put `[quota]`, `[blocked]` or `[fail]` in the prompt to simulate errors.
- `hf_space`: videos come from Wan 2.2 (`HF_SPACE_ID`); edits from Qwen-Image-Edit-2511 on a
  4-step "Lightning" Space (`HF_EDIT_SPACE_ID`), about 15–30 s each. Both spend the same free
  ZeroGPU quota. Public Spaces come and go: if one breaks, point the setting at another Space
  with the same inputs.
- **Tools** make a new job from a finished one (`action` = upscale/smooth/extend, `parent_id` =
  the original). Upscale uses SeedVR2 on Hugging Face (`HF_UPSCALE_SPACE_ID`, default
  `ByteDance-Seed/SeedVR2-3B`): it reserves 100 s of ZeroGPU per run, so a free account gets
  2–3 a day, and the API says so up front when there isn't enough left. Videos that are already
  720p or bigger (Grok's videos, for example) aren't offered: SeedVR2 wouldn't make them any bigger. `UPSCALER=mock` (a
  plain 2× resize) is the default without an `HF_TOKEN`; `UPSCALER=none` hides it. Smooth and
  the joining in Extend use ffmpeg from the `imageio-ffmpeg` package: no install, no GPU.
  Extend uses the original's model again and costs what a new clip costs there.
- `xai`: Grok Imagine Video 1.5 (Draft = `-lite` at 720p, Best = full model at 1080p).
  Image edits use `grok-imagine-image` (Standard) or `grok-imagine-image-2.0` (Best).
  Prices from https://docs.grok.com/docs/models. The real cost of each job is recorded.
  xAI needs input images of at least 512 pixels in total and at most 25 MB; the UI checks the
  size first, and xAI's other refusals (content filter, credit, rate limits) become friendly errors.
  **The key spends money: run it locally only, don't deploy a public site with it.**
  To show the credit left, also set `XAI_MANAGEMENT_KEY` and `XAI_TEAM_ID` (a management key from
  the xAI console, read with the Management API's prepaid balance endpoint). Without them the app
  still shows spending, added up from the job history.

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
