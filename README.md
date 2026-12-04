# Zuri_V

Turn a single image into a short AI-generated video, or edit the image with a text instruction
("make it an oil painting") and then animate the result.

Image editing needs a provider that supports it: `xai` (Grok Imagine, $0.02 or $0.04 per image) or
`mock` (returns your image unchanged, free). The free Wan 2.2 Space only makes videos, so the
Edit image mode is hidden when `AI_PROVIDER=hf_space`.

Work in progress, built in phases as a learning and portfolio project.

## Stack

| Part     | Tech                                             | Hosting (free)        |
| -------- | ------------------------------------------------ | --------------------- |
| Frontend | React + Vite + TypeScript + Tailwind CSS         | Vercel                |
| Backend  | Python + FastAPI + SQLite                        | Hugging Face Spaces (Docker) |
| AI       | Swappable providers: Wan 2.2 Space via `gradio_client` (free), Grok Imagine via xAI API (paid, local use) | Hugging Face (ZeroGPU) / xAI |

## Repo layout

```
Zuri_V/
├── backend/    FastAPI API, job queue, swappable AI providers
├── frontend/   React single-page app
├── .env.example  template for local secrets (copy to .env)
└── README.md
```

## Run it

Double-click `start-zuri.bat` in the project folder. It opens two windows: the backend and the frontend.
On this PC, open http://localhost:5173. Close both windows to stop.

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

## Deploy

Backend to a Hugging Face Docker Space, frontend to Vercel: see [docs/DEPLOY.md](docs/DEPLOY.md).

## Roadmap

- [x] Phase 0: repo setup
- [x] Phase 1: prove the AI works (standalone script)
- [x] Phase 2: backend (FastAPI, jobs, providers, SQLite)
- [x] Phase 3: frontend
- [ ] Phase 4: deploy (HF Space + Vercel)
- [ ] Phase 5: portfolio polish
