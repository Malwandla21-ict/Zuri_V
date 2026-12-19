# Zuri_V

Turn a photo into a short AI-generated video, or edit the photo with a text instruction
("make it look like an oil painting") and then animate the result.

![Choosing a photo, typing a motion prompt, watching progress, then switching to Edit image](docs/images/demo.gif)

A learning and portfolio project: a React frontend and a FastAPI backend, with the AI behind a
small provider interface so the same app runs on a free GPU Space, a paid API, a GPU you rent
by the hour (ComfyUI on Runpod, started and stopped from the app), or a fake provider for
development.

New to the code? Start with the short [developer guide](docs/DEVELOPER_GUIDE.pdf)
([Markdown version](docs/DEVELOPER_GUIDE.md)): how a request flows, where things live and why.

## Features

- **Animate a photo:** upload a JPEG, PNG or WebP, describe the motion, pick a length (and a
  quality, where the provider has them) and get an MP4 back.
- **Switch models in the app:** every AI that's set up appears in a Model menu (free Wan 2.2,
  paid Grok Imagine, MiniMax H3 on your own GPU, or the mock), and the length, quality and price
  controls follow it.
- **Your own GPU, one button:** **Start GPU** rents an RTX PRO 6000 on Runpod, installs ComfyUI's
  models on it and shows the setup progress and cost so far; it switches itself off after 15 idle
  minutes and survives an app restart. Zuri talks to ComfyUI's API directly: it uploads the inputs,
  sends a workflow built in code (MiniMax H3 with sound, up to 15 s, four frame shapes) and
  downloads the result. A small local LLM on the GPU (Qwen 3.5) first turns a short idea into a
  timed shot list, and you can ask for up to 4 takes of one idea.
- **New scenes from a character's photos:** H3 Reference to Video uses up to 9 photos of a saved
  character to put them in a new scene, which keeps the face and body the most consistent.
- **Edit a photo:** describe a change and get the edited image; **Animate this** sends it
  straight into the video form.
- **Background jobs with live progress:** the API answers at once and works in the background;
  the page polls for progress, so a slow generation never times out a request.
- **Honest costs:** every quality shows its price ($/second for video, $/image for edits) and
  each finished job records what it actually cost.
- **See what's left:** under the model, the free Hugging Face GPU time left today (and when it
  resets), or xAI spending today and this month plus the credit left. It refreshes after every
  job and warns before one that probably won't fit.
- **History you can manage:** every video and edit, kept in SQLite. Filter (videos, images,
  starred), search prompts and names, load more, star, rename, delete one or several at once,
  and **Use again** to put a job's photo, prompt, model and settings back in the form.
- **Improve a result:** **Upscale** (SeedVR2 redraws fine detail: on your own GPU the 7B model takes
  videos to 720p or 1080p; on the free Space the 3B model takes them to 720p), **Smooth** (doubles
  the frame rate on our own server, free and unlimited) and **Extend** (a new clip starts on the
  last frame and is joined on, up to 60 s in total). Each makes a new history item; the original
  stays. Edited images are saved as PNG, even when the AI sends WebP.
- **Upscale any video:** an Upscale tab takes a video of any length (up to 2 GB): drag the Start and
  End handles to pick up to 30 s, play just that part, and compare before and after with a wipe
  slider when it's done. Big uploads show their progress, and a job still running comes back
  after a page reload.
- **Replace character:** put your own character into a video in place of the person in it. They
  take over the moves, face and expressions (MiniMax H3 with a character-swap LoRA on your own GPU,
  or Wan 2.2 Animate free on a Hugging Face GPU). Or the
  other way round: your character's photo copies the clip's moves. Pick the best seconds of the clip,
  then a saved character or any photo, and the form checks what it can as you go (clip and photo size,
  matching shapes, length, whether the free GPU time covers it), with tips at every step.
- **Guidance everywhere:** each mode has short "how to get a good result" tips, and a finished
  Replace character video says what to change if it isn't right.
- **Characters:** collect about 20 training photos of yourself, someone who agreed, or an invented
  character. A shot list shows what's missing, photos lose their hidden location data, and the set
  downloads as a ZIP of images and captions for training a LoRA. (Training itself isn't built in yet.)
  Each character shows whether it's ready for Replace character, which needs just ONE good Full body
  photo (no character sheet).
- **Clear errors** for the things that really go wrong: out of quota or credit, blocked by the
  content filter, image too small or too large, service unreachable.
- **Works on a phone** on the same Wi-Fi, with the API keys staying on the PC.

| Desktop | Phone | Edit image |
| --- | --- | --- |
| ![Desktop layout with a finished video](docs/images/desktop.png) | ![Phone layout with a finished video and history](docs/images/phone.png) | ![Edit image mode with a photo and an edit prompt](docs/images/edit-mode.png) |

## How it works

```mermaid
flowchart LR
    Browser["React app<br/>(Vite, Tailwind)"]
    API["FastAPI<br/>routes + validation"]
    Runner["Job runner<br/>(background thread,<br/>one job at a time)"]
    DB[("SQLite<br/>job history")]
    Files[("data/<br/>uploads, videos, edits")]
    Providers{{"Provider interface"}}
    Mock["mock<br/>(free, fake)"]
    HF["hf_space<br/>Wan 2.2 videos + Qwen edits<br/>on Hugging Face (free GPU quota)"]
    XAI["xai<br/>Grok Imagine<br/>(paid API)"]

    Browser -- "POST /api/jobs, /api/edits<br/>GET /api/jobs/{id}" --> API
    API --> DB
    API --> Files
    API -- "starts" --> Runner
    Runner --> Providers
    Providers --> Mock
    Providers --> HF
    Providers --> XAI
    Runner --> DB
    Runner --> Files
    Browser -- "GET /media/..." --> Files
```

Generating a video takes minutes, far longer than an HTTP request should stay open. So the API
saves the job, answers `202 Accepted` with a job id straight away, and does the work in a
background thread. The browser asks for the job's status every few seconds until it's done:

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant R as Job runner
    participant P as AI provider

    B->>A: POST /api/jobs (photo, prompt, settings)
    A->>A: validate, save upload, create job "queued"
    A-->>B: 202 {job_id}
    A->>R: run job in the background
    R->>P: generate(photo, prompt, options)
    loop every 3 s
        B->>A: GET /api/jobs/{id}
        A-->>B: status, progress %
    end
    P-->>R: video file and cost
    R->>R: job "done" (or "failed" with a friendly message)
    B->>A: GET /api/jobs/{id}
    A-->>B: done, video_url
    B->>A: GET /media/videos/{id}.mp4
```

Every AI service implements the same small interface (`backend/app/providers/base.py`): it
declares its **capabilities** (length range, seed, sound, quality options and prices) and
implements `generate()`, plus `edit()` if it can edit images. `GET /api/health` sends the
capabilities of every provider that's set up to the frontend. It lists them in its Model
menu and builds its controls from the selected one, so adding a provider needs no frontend
changes.

| Provider   | Video length | Sound | Image editing | Cost |
| ---------- | ------------ | ----- | ------------- | ---- |
| `mock`     | 1–15 s       | no    | yes (returns the image unchanged) | free |
| `hf_space` | 1–5 s        | no    | yes (Qwen Image Edit) | free, a few videos or edits a day |
| `xai`      | 1–15 s       | yes   | yes           | video $0.02/s (720p) or $0.08/s (1080p); edits $0.02 or $0.04 per image |

## Stack

| Part     | Tech |
| -------- | ---- |
| Frontend | React 19, Vite, TypeScript, Tailwind CSS v4 |
| Backend  | Python 3.12, FastAPI, SQLite, httpx, `gradio_client` |
| AI       | Wan 2.2 and Qwen-Image-Edit on Hugging Face ZeroGPU Spaces, Grok Imagine via the xAI API, MiniMax H3 + SeedVR2 + Qwen 3.5 in ComfyUI on a rented Runpod GPU |
| Tests    | pytest with fake xAI, Runpod and ComfyUI servers (no network, no credit spent) |

## Repo layout

```
Zuri_V/
├── backend/        FastAPI API, job runner, swappable AI providers, tests
├── frontend/       React single-page app
├── design/         UI spec, design tokens, brand assets and static mockups
├── docs/           deployment guide and README images
├── start-zuri.bat  starts backend and frontend (Windows)
└── .env.example    template for local settings and secrets (copy to .env)
```

## Run it

You need Python 3.12 and Node.js.

1. Copy `.env.example` to `.env`. The default `AI_PROVIDER=mock` needs no keys.
2. Install the backend:

   ```powershell
   cd backend
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   ```

3. Install the frontend:

   ```powershell
   cd frontend
   npm install
   ```

4. Double-click `start-zuri.bat`. It opens two windows, the backend and the frontend.
   Open http://localhost:5173. Close both windows to stop.

To use a real AI, add `HF_TOKEN` (Wan 2.2 videos and Qwen edits, free) and/or `XAI_API_KEY` (Grok Imagine, paid) to
`.env` and restart: each one with a key appears in the app's Model menu. `AI_PROVIDER` picks
the one selected by default. See [backend/README.md](backend/README.md) for the API and
provider details.

### Tests

```powershell
cd backend
python -m pytest
```

```powershell
cd frontend
npm run lint
npm run build
```

### On your phone (same Wi-Fi)

1. Run `start-zuri.bat`. In the frontend window, find the line `Network: http://192.168.x.x:5173/`.
2. Open that address on your phone, connected to the same Wi-Fi as the PC.

The first time, Windows Firewall asks whether to allow Node.js. Allow it on **private networks**
only, and make sure your home Wi-Fi is set to *Private* in Windows network settings.

How it works: the phone only talks to the frontend dev server, which forwards `/api` and `/media`
requests to the backend on the PC (`server.proxy` in `frontend/vite.config.ts`). The backend
itself is never reachable from the network, so API keys in `.env` stay on the PC.

Anyone on the same Wi-Fi could open the app too, so only do this on a network you trust
(home, not a café).

### On your phone, away from home

Install [Tailscale](https://tailscale.com) (free for personal use) on the PC and the phone and
sign in to the same account on both. Then open `http://<pc-name>:5173` on the phone from
anywhere. The connection is private to your devices; nothing is exposed to the internet.

## Deploy (optional)

The app runs locally. It is ready to deploy for free (backend to a Hugging Face Docker Space,
frontend to Vercel) but isn't deployed: see [docs/DEPLOY.md](docs/DEPLOY.md). A public
deployment must offer only `mock` or `hf_space` (`PROVIDERS=hf_space`), never `xai`: the API has
no login, so any visitor could spend the xAI credit. The same goes for `RUNPOD_API_KEY`: it rents
GPUs, so it must never be on a public deployment.

## Roadmap

- [x] Phase 0: repo setup
- [x] Phase 1: prove the AI works (standalone script)
- [x] Phase 2: backend (FastAPI, jobs, providers, SQLite)
- [x] Phase 3: frontend
- [x] Phase 4: deployment setup (Dockerfile, deploy script, guide). Ready, intentionally not deployed.
- [x] Phase 5: portfolio polish (README, diagrams, demo)
- [x] Extras: xAI provider with sound, phone access, UI redesign, image editing, model switching,
  free Qwen image edits, quota and credit tracking, history management, upscale/smooth/extend,
  character training sets, Replace character with guided checks
- [x] Your own GPU: Runpod start/stop with auto-stop, ComfyUI workflows for MiniMax H3 (photo to
  video, reference to video, character swap), SeedVR2 7B upscaling, a local prompt writer, in-app
  trimming with a part preview, upload progress and live history

## Limits

- One generation runs at a time; extra jobs wait in a queue.
- Your own GPU costs by the hour (about $2.69 for an RTX PRO 6000) while it's on, and each start
  downloads about 132 GB of models (15-20 minutes) because nothing is stored between sessions.
  MiniMax H3's licence excludes some regions, so the pod is only rented in data centers outside them.
- The free Hugging Face GPU quota allows only a few videos a day. Replace character is the
  heaviest: a free account (300 s a day) fits about two 2 s Low clips, up to 10 s at Low, and
  Medium only for very short clips. A rented GPU removes this limit.
- The demo GIF and screenshots use the mock provider, which returns a sample clip and leaves
  edited images unchanged.
