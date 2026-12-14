# Zuri_V developer guide

The short version: what the parts are, how a request travels through them, where things live,
and why it was built this way. You don't need to read every file. Read this, then open a file
only when you want to change that part.

## 1. The app in one paragraph

You upload a photo, type a prompt and pick a model (the AI that does the work). The
**frontend** (React, in `frontend/`) sends all three to the **backend** (FastAPI, in `backend/`). The backend saves the photo, records a **job** in a
small database and answers straight away with a job id. A background thread then asks an
**AI provider** to make the video (or edit the image) and saves the result to disk. Meanwhile
the frontend asks "is job X done yet?" every 3 seconds and shows the result when it is. Then it
refreshes the "what's left" line: free GPU time, or money spent and credit left.

## 2. One request, start to finish

1. **Form** (`App.tsx`): you pick a photo, a prompt and a model, and press Generate.
2. **API call** (`lib/api.ts` → `createJob()`): `POST /api/jobs` with the photo, the settings and
   `provider` (the model's id).
3. **Route** (`backend/app/main.py` → `create_job`): finds that provider, checks the prompt,
   the settings against what that provider allows, the file type and size, saves the photo to `data/uploads/`, adds a `queued` row to the database, and
   answers `202 {job_id}`.
4. **Job runner** (`jobs.py` → `run_job`): runs after the answer is sent. It marks the job
   `running` and calls `provider.generate(...)`.
5. **Provider** (`providers/xai.py`, `hf_space.py` or `mock.py`): talks to the AI service,
   writes the MP4 to `data/videos/`, and returns the seed and cost.
6. **Polling** (`hooks/useJobPolling.ts`): the frontend calls `GET /api/jobs/{id}` every 3 s.
   When the status is `done` it shows the video (`JobStage.tsx`); when it's `failed` it
   shows the error message. Either way it then calls `GET /api/usage` to update what's left.

Image edits take the same path through `POST /api/edits`, `run_edit_job` and `editor.edit(...)`,
and the result is saved in `data/edits/`.

## 3. Where things live

**Backend** (`backend/app/`)

| File | What it does |
| --- | --- |
| `main.py` | All HTTP routes, input checks, CORS, serving media files |
| `usage.py` | What's left: Hugging Face GPU quota, xAI spending (from the history) and credit |
| `upscale.py` | Upscalers: SeedVR2 on Hugging Face, or a mock 2× resize |
| `replace.py` | Replace character: Wan 2.2 Animate on Hugging Face (or a mock), and its route |
| `media.py` | ffmpeg helpers: read a video, last frame, smooth, join two clips, WebP to PNG |
| `jobs.py` | Runs jobs in the background, one at a time; turns crashes into `failed` jobs |
| `db.py` | The SQLite job table: create, update, read, plus small migrations |
| `schemas.py` | The exact JSON shapes the API returns (also shown on `/docs`) |
| `config.py` | Reads settings from `.env` / environment variables |
| `providers/base.py` | The interface every AI service follows, plus the error types |
| `providers/mock.py` | Fake AI: free, returns a sample clip. Use it for UI work |
| `providers/hf_space.py` | Free Hugging Face Spaces: Wan 2.2 for videos, Qwen-Image-Edit for edits (a few a day) |
| `providers/xai.py` | Grok Imagine (paid): videos and image edits |

**Frontend** (`frontend/src/`)

| File | What it does |
| --- | --- |
| `App.tsx` | The page: form state, submit, mode switch, wiring the pieces together |
| `lib/api.ts` | Every call to the backend, and the TypeScript types for its answers |
| `hooks/useJobPolling.ts` | Asks for a job's status every 3 s until it finishes |
| `components/JobStage.tsx` | The Result card: placeholder, progress, video/image, error |
| `components/ModelPicker.tsx` | The Model menu: which AI makes the video or edit |
| `components/UsageNote.tsx` | The "what's left" line under the menu, and its "not enough left" warning |
| `components/SettingsPanel.tsx` | Length, quality, seed and cost, built from the provider's capabilities |
| `components/HistoryGrid.tsx` | The History card: filters, search, select and delete, load more |
| `components/JobManage.tsx` | The Result card's tools: star, rename, use again, delete |
| `components/JobTools.tsx` | The Result card's Improve row: upscale, smooth, extend |
| `lib/estimate.ts` | How much free GPU time a Wan video or Qwen edit will use |
| `index.css` | Design tokens (colours, radii, fonts) for Tailwind |

**Other:** `design/` holds the approved UI spec and mockups, `docs/` the deploy guide,
`.env` your local settings and keys (never committed).

## 4. The decisions that shape everything

**Background jobs + polling, not one long request.**
A video takes from a few seconds to several minutes. A web request that stays open that long
breaks easily (timeouts, phone screen locks, Wi-Fi blips). So the API answers at once and the
page checks back. Polling every 3 s is simpler than WebSockets and survives a dropped connection:
if one check fails, the next one just tries again.

**The provider interface.**
The rest of the app never knows which AI it's using. Each provider declares its
**capabilities** (length range, seed, sound, qualities and prices) and implements `generate()`
(and `edit()` if it can edit images). `GET /api/health` sends the capabilities to the frontend,
which builds its controls from them. The backend loads every provider that's set up (mock
always, the others when their key is in `.env`), the frontend lists them in its **Model** menu,
and each job says which one it wants (`provider`). Switching models changes the sliders and
prices without any provider-specific frontend code.

**A mock provider for development.**
Real generations cost money or scarce free quota. The mock costs nothing and can fake failures:
put `[quota]`, `[blocked]` or `[fail]` in the prompt to see each error screen.

**One job at a time.**
A lock in `jobs.py` makes extra jobs wait as `queued`. The free GPU quota is tiny, and with a
paid provider it stops a double-click from paying twice.

**Errors written for people.**
Providers raise `ProviderError` (or `QuotaExceededError` / `ContentBlockedError`) with a message
that's safe to show. The job stores an `error_code` and that message, and the UI shows them.
Unexpected bugs get logged in full but shown to the user only as "Something went wrong".

**SQLite for history.**
A whole database in one file (`backend/data/zuri.db`), built into Python, no server to run.
When a new column is added, `db.py` adds it to older databases automatically (`ADDED_COLUMNS`).

**Image edits reuse the job system.**
Instead of building a second system, an edit is just a job with `kind = "image"`. It gets the
same queue, polling, history and error handling for free.

**Free edits use a different model than free videos.** Wan only makes videos, so the `hf_space`
provider edits with Qwen-Image-Edit (same company, same `HF_TOKEN`, same daily quota). An editor
has its own `label`, so the Model menu says "Qwen Image Edit" in Edit mode and "Wan 2.2" in
Animate mode. It runs on a fast 4-step Space because the official one asks for more GPU time
per edit than a free account gets.

**Deleting hides the row and removes the files.** The database row stays (with `deleted_at`), so
money already spent still counts in the spending totals; the photo and result files are gone.
Jobs still running can't be deleted, because the runner would write their files afterwards.
History loads 24 at a time; **Load more** asks for the jobs older than the last one shown.

**Improving a result makes a new job.** Upscale, Smooth and Extend each create a new row with
`action` and `parent_id`, and their own copy of the photo, so deleting one never breaks another.
Smooth and the joining in Extend run ffmpeg on our own server (bundled by `imageio-ffmpeg`), so
they're free. Upscale calls SeedVR2, which reserves 100 s of GPU per run: the API checks the
quota first and says so rather than failing later. Extend starts the next clip on the last frame
and drops that repeated frame when joining, so the cut doesn't stutter.

**Replace character is a job made from a scene clip.** `POST /api/replacements` takes a video and
ONE character photo. Only the chosen seconds are kept (`media.cut_scene`, at most 1280 px and
30 fps), so the upload to the AI is small and "Use again" gets exactly the same clip. The job is a
normal `video` row with `action = "replace"`, the clip in `scene_filename` and `swap | motion` in
`replace_mode`. Wan Animate's Space asks for GPU time by clip length and runs on "xlarge" GPUs,
which count double, so a 2 s Low clip needs 110 s: the API checks the quota first, and the form
shows the cost of each choice and the longest clip a free day can cover. The advice shown in the
app lives in `frontend/src/lib/guides.ts`, one place for every mode.

**"What's left" comes from the source when it can.** The free GPU time is read live from your
Hugging Face account (`get_zero_gpu_quota`). xAI spending is added up from the app's own job
history, because every job already records its real cost. The xAI credit left needs a separate
management key, so it's optional. A check that fails becomes a short note, never a broken page.
The warning before a job is an estimate: the app still lets you try.

**xAI edits ask for the image inside the answer** (`response_format: "b64_json"`), so there's no
second download and no temporary link that could expire first.

**Safety on the edges.**
- Uploads: only JPEG/PNG/WebP, size checked while streaming (limit `MAX_UPLOAD_MB`).
- Prompts: 500 characters at most.
- Only `data/uploads`, `data/videos` and `data/edits` are served, never the database file.
- CORS only allows the frontend's own address.

## 5. Security and money rules

- **Keys live in `.env` only.** It's git-ignored. Variables starting with `VITE_` end up in the
  browser, so never put a secret in one.
- **Phone access goes through the Vite proxy** (`vite.config.ts`). The phone talks only to the
  frontend dev server, which forwards `/api` and `/media` to the backend on your PC. The backend
  is never reachable from the network, so your keys stay on the PC.
- **The xAI management key is more powerful than the API key** (it can top up credit). Keep it in
  `.env` only. The app only uses it to read the balance.
- **Never offer xai on a public site** (no `XAI_API_KEY` there; set `PROVIDERS=hf_space`). The app
  has no login, so any visitor could pick Grok and spend your credit. That's one reason the app
  is deliberately not deployed.

## 6. Everyday tasks

| I want to... | Do this |
| --- | --- |
| Run the app | Double-click `start-zuri.bat`, open http://localhost:5173 |
| Switch AI | Pick it in the app's Model menu. To add one, put its key (`HF_TOKEN`, `XAI_API_KEY`) in `.env` and restart the backend. `AI_PROVIDER` sets the default |
| See quota or credit left | It's under the Model menu. For xAI credit, add `XAI_MANAGEMENT_KEY` and `XAI_TEAM_ID` to `.env` |
| Try the error screens | Use `mock` and put `[quota]`, `[blocked]` or `[fail]` in the prompt |
| See the API | Open http://localhost:7860/docs while the backend runs |
| Run backend tests | `cd backend`, then `python -m pytest` (venv active) |
| Check the frontend | `cd frontend`, then `npm run lint` and `npm run build` |
| Add a new AI service | New file in `providers/` with a class extending `VideoProvider` (give it a `name` and `label`); add it to `create_provider()` and `AVAILABLE_PROVIDERS` in `providers/__init__.py`. It appears in the Model menu, no frontend change needed |
| Change the look | Read `design/DESIGN.md` first; colours and sizes are in `frontend/src/index.css` |

## 7. Words you'll see in the code

| Word | Meaning |
| --- | --- |
| **Job** | One request to make a video or edit an image. Statuses: `queued` → `running` → `done` or `failed` |
| **Provider** | A class that talks to one AI service. The UI calls it a "model" |
| **Capabilities** | What the active provider supports, sent to the frontend so it can adapt |
| **Polling** | Asking the server for news over and over on a timer |
| **Seed** | A number that makes a result repeatable: same photo, prompt and seed give the same video |
| **ZeroGPU quota** | Hugging Face's free daily GPU time; when it runs out, the Space refuses jobs until it refills |
| **CORS** | The browser rule that blocks one website from reading another's answers unless the server allows it |
| **Proxy** | The dev server passing requests on to the backend, so the browser only ever talks to one address |
| **`202 Accepted`** | The HTTP status meaning "got it, working on it in the background" |
| **Mock** | A fake stand-in used for development and tests |
| **Management key** | A second xAI key for account tasks like reading the credit; not used to generate |

## 8. Tests in one line

The 117 backend tests (`backend/tests/`) run the API on the mock and fake everything outside:
the xAI server, the Hugging Face Spaces and the usage checks. Nothing is spent; they take a second.
