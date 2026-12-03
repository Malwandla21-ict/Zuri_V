# Zuri_V frontend

React + Vite + TypeScript + Tailwind CSS single-page app.

## Structure

```
src/
├── App.tsx                 page layout + form/job state
├── lib/api.ts              every call to the backend (types mirror backend schemas)
├── lib/format.ts           "5 minutes ago" formatting
├── hooks/useJobPolling.ts  polls GET /api/jobs/{id} every 3 s until done/failed
├── hooks/useElapsed.ts     ticking elapsed-time counter
└── components/
    ├── Header.tsx          logo + provider badge (demo / live / offline)
    ├── ImageDropzone.tsx   drag-and-drop upload with preview and validation
    ├── PromptInput.tsx     prompt box, counter, suggestion chips
    ├── JobStage.tsx        empty → progress → video player / friendly error
    ├── HistoryGrid.tsx     past generations (hover to play)
    └── icons.tsx           inline SVG icons
```

## Run locally

Start the backend first (see `backend/README.md`), then:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

The API address comes from `VITE_API_URL` in the **repo-root** `.env`
(`vite.config.ts` sets `envDir: '..'`). Only `VITE_*` variables reach the browser,
so secrets like `HF_TOKEN` are never bundled.

## Scripts

| Command           | What it does                               |
| ----------------- | ------------------------------------------ |
| `npm run dev`     | dev server with hot reload                 |
| `npm run build`   | type-check (`tsc`) + production build      |
| `npm run lint`    | lint with oxlint                           |
| `npm run preview` | serve the production build locally         |
