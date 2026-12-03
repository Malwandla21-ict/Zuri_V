# Zuri_V

Turn a single image into a short AI-generated video.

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

## Deploy

Backend to a Hugging Face Docker Space, frontend to Vercel: see [docs/DEPLOY.md](docs/DEPLOY.md).

## Roadmap

- [x] Phase 0: repo setup
- [x] Phase 1: prove the AI works (standalone script)
- [x] Phase 2: backend (FastAPI, jobs, providers, SQLite)
- [x] Phase 3: frontend
- [ ] Phase 4: deploy (HF Space + Vercel)
- [ ] Phase 5: portfolio polish
