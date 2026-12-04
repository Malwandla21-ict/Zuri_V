# Zuri_V UI redesign: implementation spec

This folder is the hand-off for restyling `frontend/`. Implement it in the existing React + TypeScript +
Tailwind v4 app. **Keep all current behaviour, API calls and state logic** (`App.tsx`, `useJobPolling`,
`lib/api.ts`, `lib/estimate.ts`). This is a visual and UX pass, plus the small behaviour changes listed in
"Changes from the current UI".

| File | What it is |
| --- | --- |
| `DESIGN.md` | This spec: tokens, layout, every component and state, copy, behaviour changes. |
| `theme.css` | Tailwind v4 `@theme` tokens, base styles and the slider CSS. Becomes `frontend/src/index.css`. |
| `brand/` | Logo mark (light, dark, small), `favicon.svg`, app icons (SVG and PNG). |
| `mockups/*.html` | The approved designs as static HTML with inline styles. Open them in a browser for exact pixel values. They are a reference, not code to copy: rebuild them as React components with Tailwind classes. |

Mockups, by state:

| Mockup | Shows |
| --- | --- |
| `Phone-1-Start` | 390 px, empty form, empty result, history |
| `Phone-2-Ready` | Photo chosen, prompt typed (focused), settings open (xAI), Generate enabled |
| `Phone-3-Generating` | Form locked, "Generating…" button, progress, running card in history |
| `Phone-4-Done` | Portrait video in the player, details, Download MP4 |
| `Phone-5-Offline` | "API offline" pill, offline banner, no settings |
| `Result-States` | Every result-card state: empty, uploading, queued, generating, connection lost, done, 3 failures |
| `Desktop-1-Start` … `Desktop-4-Offline` | 1440 px: start, generating, done (picked from history), offline |
| `Components` | Status pills, buttons, settings per provider, dropzone drag/error, form errors, history card states, done-with-seed, empty/loading history |
| `Brand-Board` | Logo, favicon and colour reference |

The live design canvas (for the owner, needs their login):
https://claude.ai/code/artifact/b26b39d6-623d-42c2-9ce9-b58d208a35af

---

## 1. Principles

- A calm, well-made tool. Warm neutrals, black ink, **one** accent (vermilion `#D9472B`) used only for the
  logo, the progress bar and the "running" dot.
- No gradients, glows, glass, gradient text, sparkle icons, emoji or hero sections. Flat colour, 1 px borders,
  no drop shadows.
- Mobile-first. The phone layout is the primary design; desktop is the same pieces in two columns.
- Every state has an explicit design. Don't invent new ones without checking the mockups.

## 2. Brand

- **Mark:** three offset frames (a still image becoming a sequence). The back frame is a 28 % ink outline,
  the middle a solid ink outline filled with the background colour, the front a solid vermilion frame.
  - `brand/logo-mark.svg`: 48 px and up, on light backgrounds.
  - `brand/logo-mark-small.svg`: 20–32 px (the app header). Heavier strokes.
  - `brand/logo-mark-on-dark.svg`: on ink backgrounds.
  - The middle frame's fill must match the background it sits on (white on cards, `#1A1916` on dark).
- **Wordmark:** the text `Zuri_V`, live text in Archivo 800, letter-spacing `-0.035em`. Always this casing,
  never a different font. Header size 19 px on phone, 22 px on desktop, 8–10 px gap after the mark.
- **Favicon and icons:** copy into `frontend/public/` and update `index.html`:
  ```html
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
  <meta name="theme-color" content="#F6F4F0" />
  ```
  `favicon.svg` replaces the current play-button favicon. `icon-192.png` / `icon-512.png` are for a web
  manifest if one is added later.

## 3. Tokens

All tokens are in `theme.css` as Tailwind v4 theme variables, so they become utilities (`bg-paper`,
`text-muted`, `border-line`, `rounded-card` …).

| Token | Hex | Use |
| --- | --- | --- |
| `ink` | `#1A1916` | Body text, primary button, slider, focus ring, selected outline |
| `ink-hover` | `#33312C` | Primary button hover; the busy "Generating…" button |
| `muted` | `#67635C` | Secondary text, labels' helper text, counters |
| `faint` | `#8A857C` | Placeholders, disabled button text, queued dot |
| `line` | `#E6E3DD` | Card borders, dividers, slider track, disabled button fill |
| `line-strong` | `#CFCAC1` | Input borders, secondary button borders, dropzone dashes |
| `paper` | `#F6F4F0` | Page background, empty/progress result box, status pill |
| `paper-2` | `#FBFAF8` | Dropzone fill, selected quality card, disabled textarea |
| `sunken` | `#EFECE6` | Backdrop behind the photo preview, loading skeletons |
| `surface` | `#FFFFFF` | Cards, inputs, secondary buttons |
| `accent` | `#D9472B` | Logo front frame, progress fill, running dot. **Never put text on it.** |
| `ok` | `#1F8A4C` | Provider-online dot |
| `danger` / `danger-ink` / `danger-bg` / `danger-line` | `#B42318` / `#8C1D13` / `#FCEFED` / `#F2C7C1` | Errors, offline |
| `warn-ink` / `warn-bg` | `#7A4F00` / `#FFF6E0` | "Lost connection to the server, retrying…" |

Radii: cards 16 px (`rounded-card`), boxes, buttons and the video 12 px (`rounded-box`), inputs,
secondary buttons and thumbnails 10 px (`rounded-field`), pills `rounded-full`.

Spacing: page gutter 16 px on phone and 24 px from `md`. Card padding 16 px on phone, 24 px from `lg`. 20 px
between form fields, 16 px between cards on phone, 24 px on desktop.

### Fonts

Archivo from Google Fonts (weights 400, 500, 600, 800). In `index.html` `<head>`:

```html
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@400;500;600;800&display=swap" rel="stylesheet" />
```

Type scale:

| Role | Size / weight | Notes |
| --- | --- | --- |
| Wordmark | 19 px (phone), 22 px (desktop) / 800, `tracking-[-0.035em]` | |
| Card heading (`h2`: New video, Result, History) | 18 px / 600, `tracking-[-0.01em]` | |
| Field label | 14 px / 600 | |
| Body, inputs | 16 px / 400 | **Inputs must stay ≥ 16 px on phones** or iOS Safari zooms on focus. 15 px is fine from `lg`. |
| Secondary text | 14 px / 400, `text-muted` | |
| Small meta (counter, history time, slider ends) | 13 px (12 px for slider ends) | |
| Progress percentage | 44 px (phone), 80 px (desktop) / 800, `tracking-tight`, `tabular-nums` | |

Use `tabular-nums` for the counter, timer, percentage, length and seed.

## 4. Layout

```
phone (< 1024 px)                 desktop (≥ 1024 px)
┌──────────── header ───────────┐ ┌────────────── header ──────────────┐
│ [offline banner]              │ │ [offline banner, full width]        │
│ ┌ New video (form) ─────────┐ │ │ ┌ New video ─┐ ┌ Result ──────────┐ │
│ └───────────────────────────┘ │ │ │ 420 px     │ │ 1fr              │ │
│ ┌ Result ───────────────────┐ │ │ └────────────┘ └──────────────────┘ │
│ └───────────────────────────┘ │ │ ┌ History (4 columns) ────────────┐ │
│ ┌ History (2 columns) ──────┐ │ │ └─────────────────────────────────┘ │
│ └───────────────────────────┘ │ └─────────────────────────────────────┘
└───────────────────────────────┘
```

- Page background `bg-paper`. Each section (form, result, history) is a white card:
  `rounded-card border border-line bg-surface p-4 lg:p-6`.
- Container: `mx-auto w-full max-w-6xl px-4 md:px-6` (1152 px max). Header uses the same container.
- Below `lg`: one column, in the order **form → result → history**. Between `md` and `lg` cap the column
  at `max-w-2xl` and centre it so the cards don't stretch too wide on tablets.
- From `lg`: `grid grid-cols-[minmax(0,380px)_minmax(0,1fr)] gap-6`, then
  `xl:grid-cols-[420px_minmax(0,1fr)]`, `items-start`. The form card can be `lg:sticky lg:top-6`.
- History grid: `grid grid-cols-2 gap-x-3 gap-y-4 sm:grid-cols-3 lg:grid-cols-4 lg:gap-x-5 lg:gap-y-6`.
- Main padding: `pt-4 pb-8` on phone, `lg:pt-8 lg:pb-16`.

## 5. Components

Class lists are a starting point; match the mockups.

### Header (`Header.tsx`)

- `bg-surface border-b border-line`; inner container `h-14 lg:h-16 flex items-center justify-between gap-3`.
- Left: mark (`logo-mark-small.svg` as an inline SVG component, 24 px phone / 28 px desktop) + wordmark,
  wrapped in a link to `/`.
- Right: **status pill** `inline-flex items-center gap-1.5 h-7 lg:h-[30px] px-2.5 lg:px-3 rounded-full
  text-[13px] lg:text-sm font-medium whitespace-nowrap` with a 7 px dot:

  | State | Text | Pill | Dot |
  | --- | --- | --- | --- |
  | Health loading | `Connecting…` | `bg-paper text-muted` | `faint`-ish `#B5AFA5` |
  | Provider `xai` | `Grok Imagine (xAI)` | `bg-paper text-ink` | `ok` |
  | Provider `hf_space` | `Wan 2.2 on Hugging Face` | `bg-paper text-ink` | `ok` |
  | Provider `mock` | `Mock provider (sample video)` | `bg-paper text-ink` | `ok` |
  | Offline | `API offline` | `bg-danger-bg text-danger-ink font-semibold` | `danger` |

### Offline banner (in `App.tsx`)

`role="alert"`, `flex gap-3 items-start lg:items-center rounded-box border border-danger-line bg-danger-bg
p-3.5 lg:px-5 lg:py-4`. Wi-fi-off icon (22 px, `text-danger`), then:

- Title `Can't reach the API` (15 px / 600, `text-danger-ink`).
- Body `Locally, start the backend on port 7860. A sleeping free server can take a minute to wake up.`
  (14 px, `text-danger-ink`).
- **Try again** secondary button tinted red (`border-danger-button-line text-danger-ink bg-surface`). Phone:
  under the text. Desktop: right-aligned in the row. It re-runs `getHealth()` and `loadHistory()`; the banner
  disappears when they succeed.

### Form card (`New video`)

`<form>`: `flex flex-col gap-5`, `h2` "New video". Set `aria-busy` while generating.

**Photo field (`ImageDropzone.tsx`)**: field label `Photo` (14/600) above.

- *Empty:* the **whole box is the tap target** (a `<label>` for the hidden file input, or a `<button>`), height
  176 px phone / 220 px desktop, `border-[1.5px] border-dashed border-line-strong bg-paper-2 rounded-box`,
  centred column: 44 px white circle with an upload icon, then
  - touch: `Tap to choose a photo` (16/600);
  - mouse (`pointer-fine:`): `Drop a photo here or choose a file` (15/600, "choose a file" underlined);
  - `JPEG, PNG or WebP · up to 10 MB` (14, muted).
- *Dragging over:* solid `border-ink bg-paper`, icon circle turns ink with a white icon, text
  `Drop to use this photo`.
- *Rejected file:* dashed border turns `#E3A69D`; the error appears below the box as an inline error line
  (see Form messages): `Use a JPEG, PNG or WebP image.` / `Image must be under 10 MB.`
- *Chosen:* bordered box, `overflow-hidden rounded-box border border-line`.
  - Image area: `bg-sunken`, height 220 px phone / 240 px desktop, `<img class="h-full w-auto object-contain">`
    centred, so portrait photos aren't cropped.
  - Footer row `border-t border-line px-3 py-2.5 flex items-center justify-between gap-3`: file name
    (14/500, truncate) over `1080 × 1440 · 2.1 MB` (13, muted; pixel size from the existing probe, file size
    from `File.size`), then **Change** and **Remove** secondary buttons.
  - While generating: buttons disabled at 45 % opacity.

**Motion prompt:** label row `flex justify-between items-baseline`: `Motion prompt` (14/600) and the counter
`94 / 500` (13, muted, tabular). The counter turns `#8A4B00` and semibold from 450 characters.
Textarea: `min-h-28 rounded-field border border-line-strong px-3.5 py-3 text-base leading-[1.45]
resize-y`, placeholder `The person smiles and slowly turns their head`. Focus: `border-ink` plus a 3 px
`line`-coloured ring (`focus:outline-3 focus:outline-line`). Disabled: `bg-paper-2 text-muted
border-line resize-none`. Keep Ctrl/Cmd + Enter to submit.

**Settings (`SettingsPanel.tsx`)**: keep `<details>`; only shown once `health` has loaded.

- Wrapper `rounded-box border border-line`.
- `<summary>`: `h-[52px] lg:h-12 px-3.5 flex items-center justify-between`: `Settings` (15/600) then the
  summary text (14, muted), e.g. `15 s · Draft · 720p`, `3 s · seed 48213`, `2 s`. Chevron down when closed,
  up when open.
- Body: `border-t border-line px-3.5 py-4 flex flex-col gap-5`.
- **Quality** (only when `caps.qualities.length > 0`): `<fieldset>`, legend `Quality` (14/600), then a
  `grid grid-cols-2 gap-2` of radio cards. Each card is a `<label>` containing a real
  `<input type="radio" class="accent-ink size-[18px]">` and two lines: the quality name (15/600) and
  `720p · $0.02/s` (13, muted). Selected card: `border-[1.5px] border-ink bg-paper-2`; others
  `border-[1.5px] border-line bg-surface`. Min height 64 px.
  - The backend labels look like `Draft · 720p`. Split on ` · ` so the first part is the name and the rest
    goes on the second line with the price.
- **Length:** label row: `Length` (14/600) and the value `15 s` (15/600, tabular). Then
  `<input type="range" class="zv-range">` with `--fill` set (see `theme.css`). Then a row with the min and max
  (`1 s` … `15 s`, 12 px muted). Then the cost line (14, muted) with the amount in ink/600:
  - USD: `Costs about $0.30 · includes sound` (drop "· includes sound" when `has_audio` is false).
  - GPU quota: `Reserves about 38 s of free GPU quota · output 832×480`.
  - Free: `Free (mock provider returns a sample clip).`
- **Seed** (only when `caps.supports_seed`): label `Seed (optional)` (the "(optional)" part is 400, muted),
  `<input type="number" inputmode="numeric">` 44 px tall, placeholder `Random`, then the helper
  `Same photo, prompt and seed give the same video. Leave empty for random.` (13, muted).

**Form messages:** `role="alert"` line above the Generate button, 14 px `text-danger` with a 16 px
alert-circle icon. Same messages as today.

**Generate button:** full width, `h-[52px] lg:h-12 rounded-box text-base font-semibold`.

| State | Look |
| --- | --- |
| Ready | `bg-ink text-white hover:bg-ink-hover` |
| Disabled (no photo or prompt) | `bg-line text-faint cursor-not-allowed`, plus helper below: `Add a photo and a prompt to generate.` (13, muted, centred) |
| Disabled (offline, no health) | same, helper: `Settings appear once the API is back.` |
| Busy | `bg-ink-hover text-white`, `animate-spin` 18 px spinner + `Generating…` |
| Ready, mouse only | optional helper `or press Ctrl + Enter in the prompt` (`pointer-fine:` only) |

### Result card (`JobStage.tsx`)

Card with `h2` "Result", `flex flex-col gap-3 lg:gap-4`, `aria-live="polite"`. The inner "box" is
`rounded-box bg-paper`, at least 16:9 (`aspect-video` for empty/uploading; `min-h-[183px] lg:aspect-video`
for progress and failure boxes).

| State | Box contents |
| --- | --- |
| **Empty** | Centred: 36 px (48 desktop) ghost logo mark in `#B5AFA5`/`#D3CFC7`, then `The video will appear here.` (15–16, muted). |
| **Uploading** | Centred: 24 px ink spinner, `Uploading…` (15/600), then file name and size (14, muted). |
| **Queued** | Top row: grey dot (`faint`) + `Waiting in queue` (15/600) on the left, elapsed `0:12` (15/600, tabular) on the right. Then `0%` in the big size in `#B5AFA5`, an empty 6 px bar (`bg-line rounded-full`), then the provider hint (14, muted). |
| **Generating** | Same layout: vermilion dot + `Generating`, timer `1:42`, big `64%` in ink, 6 px bar (8 px desktop) filled with `bg-accent`, then the hint. Bar is `role="progressbar"` with `aria-valuenow`. If `progress` is null while running, show the bar as an indeterminate 30 % segment and hide the number. |
| **Connection lost** | Generating layout plus, below the box, a `role="status"` notice `rounded-field bg-warn-bg text-warn-ink px-3 py-2.5 text-sm` with a wi-fi-off icon: `Lost connection to the server, retrying…` |
| **Done** | See below. |
| **Failed** | `role="alert"` box `bg-danger-bg border border-danger-line`: 24 px alert-circle icon (`text-danger`), title (17/600, `text-danger-ink`), message (14, `text-danger-ink`, line-height 1.45). |

Wait hints stay as they are (`WAIT_HINTS`): mock `The mock provider takes a few seconds.`, hf_space
`This usually takes 1–5 minutes.`, xai `This can take a few minutes.`

Failure titles (`ERROR_TITLES`): `quota_exceeded` → `Out of quota or credit`, `content_blocked` →
`Blocked by the content filter`, anything else → `Generation failed`. The message under the title is
`job.error_message` from the backend. The mockups use these example messages; if the backend's messages are
more technical, rewrite them in this tone in the backend:

- quota: `Your xAI credit has run out. Top up your account, then try again.`
- content filter: `The provider declined this photo or prompt. Try a different photo, or reword the prompt.`
- other: `The provider didn't return a video. Try again in a minute.`

**Source row** (under Queued, Generating and Failed boxes): `flex items-center gap-3`, 48 px square
thumbnail of `job.image_url` (`rounded-lg object-cover`), and the prompt (14, muted, `line-clamp-2` on
phone).

**Done:**

- Player: native `<video controls autoPlay loop playsInline muted={!hasAudio}>` (keep the current
  autoplay and muting logic). Wrapper `overflow-hidden rounded-box bg-black flex justify-center`. **Use the
  video's own aspect ratio**: `max-h-[70svh] w-auto max-w-full object-contain` on the video, so portrait
  clips fill the phone screen instead of being letterboxed in a 16:9 box. Use the poster as today.
  (The control bar in the mockups is just a stand-in for the browser's native controls.)
- Prompt (16 px, line-height 1.45), then details (14, muted), joined with ` · `:
  `15 s · Draft · 720p · $0.30`, `3 s · seed 48213`. Quality is the full backend label.
- Actions: **Download MP4** primary button with a download icon (`h-12 rounded-box`, full width on phone,
  auto width and right-aligned next to the text from `lg`). **Reuse seed** secondary button beside it
  (shown when the provider supports seeds); on phone the two share a 2-column grid. The download error, if
  any, shows below as an inline error line.

### History card (`HistoryGrid.tsx`)

- Section card; header row: `h2` History + **Refresh** secondary button with a refresh icon (shows
  `Loading…` while loading, keep its width stable).
- Item: a `<button>` (full card), `flex flex-col gap-2 lg:gap-2.5 text-left`.
  - Thumbnail `aspect-video rounded-field bg-sunken object-cover`. Done items get a duration badge bottom-right:
    `absolute right-1.5 bottom-1.5 rounded-md bg-ink px-1.5 py-0.5 text-xs font-semibold text-white`
    (`15 s`). Failed thumbnails at `opacity-45`.
  - Prompt: 14/500, `truncate`.
  - Meta line, 13 px:

    | Status | Meta |
    | --- | --- |
    | done | `timeAgo()` in muted, e.g. `5 minutes ago`, `Yesterday` (capitalise the first letter) |
    | queued | grey dot + `Queued`, muted |
    | running | vermilion dot + `Running · 64%` (just `Running` when progress is null), ink, 500 |
    | failed | `Failed`, `text-danger` 500 |
  - Selected (the job shown in the result card): `outline-2 outline-ink outline-offset-4 rounded-field`,
    `aria-current="true"`.
- Empty: a `bg-paper rounded-box h-[140px]` box with `No videos yet. Your first one will show up here.`
- First load: 2 (phone) or 4 (desktop) skeleton cards in `bg-sunken`.
- Offline: same box as empty with `Couldn't load history. Refresh once the API is back.`

### Buttons (summary)

| Kind | Classes |
| --- | --- |
| Primary | `bg-ink text-white hover:bg-ink-hover rounded-box font-semibold`, 48–52 px tall |
| Secondary | `bg-surface border border-line-strong text-ink rounded-field text-sm font-semibold hover:bg-paper-2` |
| Secondary, danger tint | as secondary with `border-danger-button-line text-danger-ink` |
| Disabled | primary: `bg-line text-faint`; secondary: `opacity-45` |

Touch target: secondary buttons are **44 px tall on touch screens** (`pointer-coarse:h-11`) and 36–40 px with
a mouse. The mockups draw some at 36–40 px; follow this rule.

### Icons

Inline stroke SVGs, 24 × 24 viewBox, `stroke-width` 1.75 (2 at 16 px), round caps and joins,
`stroke="currentColor"`, `aria-hidden="true"`. Paths are in the mockups: upload, chevron, refresh,
download, alert-circle, wifi-off, play, volume, fullscreen. No icon library is needed.

## 6. Changes from the current UI

Everything above is new styling. These are **behaviour** changes on top:

1. **Phone scrolling:** after tapping Generate, and after tapping a history card, scroll the **Result card**
   into view (`resultRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })`). Today
   `handlePick` scrolls to the top of the page, which on a phone shows the form, not the video. On
   desktop (≥ 1024 px) keep scrolling to the top.
2. **Offline banner** gets a **Try again** button (re-runs health and history).
3. Header status becomes a **pill with a dot**, including a `Connecting…` state.
4. **Video player** keeps the clip's own aspect ratio (capped at 70svh) instead of a fixed 16:9 box.
5. **Dropzone:** the whole area is tappable, and the wording changes with the pointer type.
6. **Photo preview footer** shows pixel size and file size.
7. **History:** duration badge on finished thumbnails, `Running · 64%` for the active job, skeletons while
   loading.
8. **Generate** shows a helper line when disabled, and a spinner when busy.
9. **Prompt counter** turns amber at 450 / 500.
10. **Source row** (thumbnail + prompt) under in-progress and failed results.
11. **Favicon, touch icon, theme-color** from `brand/`.

## 7. Accessibility checklist

- Text contrast: ink on white 17.6:1, muted on white 6.0:1 and on paper 5.4:1, danger-ink on danger-bg
  8.1:1, warn-ink on warn-bg 6.6:1, danger on white 6.6:1. `faint` is only 3.7:1: use it for placeholders
  and disabled text, nothing people must read.
- Never put white text on the vermilion accent (4.3:1, fails for normal text).
- Visible focus everywhere: the base `:focus-visible` outline in `theme.css`.
- Result card `aria-live="polite"`; failures `role="alert"`; progress bar `role="progressbar"` with values.
- All controls are real `<button>`, `<input>`, `<label>`; quality options are real radios in a `<fieldset>`.
- Respect `prefers-reduced-motion`: disable the spinner rotation and smooth scrolling (use
  `motion-safe:animate-spin`, `motion-safe:` scroll behaviour).

## 8. Out of scope

- A dark theme is not designed yet. The tokens are named by role so one can be added later with a second set
  of values.
- No new pages, routes or settings beyond what's listed.
