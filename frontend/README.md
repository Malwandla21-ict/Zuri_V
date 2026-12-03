# Zuri_V frontend

React + Vite + TypeScript + Tailwind CSS single-page app.

## Structure

```
src/
├── App.tsx                 page layout + form/job state
├── lib/api.ts              every call to the backend (types mirror backend schemas)
├── lib/estimate.ts         output size + GPU quota estimate (ported from the Space's app.py)
├── lib/format.ts           "5 minutes ago" formatting
├── hooks/useJobPolling.ts  polls GET /api/jobs/{id} every 3 s until done/failed
└── components/
    ├── Header.tsx          app name + which provider the API is using
    ├── ImageDropzone.tsx   drag-and-drop upload with preview and validation
    ├── SettingsPanel.tsx   quality, length, seed and cost, built from the provider's capabilities
    ├── JobStage.tsx        placeholder → progress → video / error
    └── HistoryGrid.tsx     past generations
```

## Run locally

Start the backend first (see `backend/README.md`), then:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

In development the app calls `/api/...` on its own address, and the dev server forwards those
requests to the backend (`server.proxy` in `vite.config.ts`, target `http://localhost:7860`,
override with `API_PROXY_TARGET`). That's what lets a phone on the same Wi-Fi use it:
`npm run phone` serves the app on the local network.

A production build (e.g. on Vercel) calls `VITE_API_URL` directly. Only `VITE_*` variables
reach the browser, so secrets like `HF_TOKEN` and `XAI_API_KEY` are never bundled.

## Scripts

| Command           | What it does                               |
| ----------------- | ------------------------------------------ |
| `npm run dev`     | dev server with hot reload                 |
| `npm run phone`   | same, also reachable from your phone on the local network |
| `npm run build`   | type-check (`tsc`) + production build      |
| `npm run lint`    | lint with oxlint                           |
| `npm run preview` | serve the production build locally         |
