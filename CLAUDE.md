# Zuri_V

Image-to-video web app: FastAPI backend in `backend/`, React + Vite + TypeScript + Tailwind v4 frontend in
`frontend/`. See `README.md` for running it.

## UI design

The approved UI redesign lives in `design/`. Read `design/DESIGN.md` before changing anything in
`frontend/`: it has the tokens, layout, every component state, copy and the behaviour changes to make.

- `design/theme.css` becomes `frontend/src/index.css` (Tailwind v4 `@theme` tokens).
- `design/brand/` holds the logo mark, favicon and app icons for `frontend/public/`.
- `design/mockups/*.html` are static reference renders (open in a browser). Rebuild them as React components
  with Tailwind classes; don't paste their inline styles into the app.
- Keep the existing API, polling and state logic; the redesign is visual plus the listed behaviour changes.
