# Deploying Zuri_V

Both parts deploy for free, with no credit card:

| Part     | Host                         | URL pattern                                  | How it updates                    |
| -------- | ---------------------------- | -------------------------------------------- | --------------------------------- |
| Backend  | Hugging Face Docker Space    | `https://<hf-username>-zuri-v-api.hf.space`  | `python scripts/deploy_space.py`  |
| Frontend | Vercel (Hobby plan)          | `https://<project>.vercel.app`               | automatically on every `git push` |

Deploy the backend first: the frontend needs its URL.

## 1. Backend on Hugging Face Spaces

### 1.1 Create a write token (one time)

Your `HF_TOKEN` in `.env` is read-only. That's right for the running app, but uploading code needs write access.

1. Go to https://huggingface.co/settings/tokens → **Create new token**.
2. Type **Write**, name it `zuri-v-deploy`.
3. Copy it.

### 1.2 Log in the `hf` tool (one time)

In PowerShell, from `backend/` with the venv active:

```powershell
hf auth login
```

Paste the write token when asked. Answer **n** to "Add token as git credential?".
The token is saved in your user folder, not in the project.

### 1.3 Deploy

```powershell
python scripts/deploy_space.py
```

The first run creates the public Space `<hf-username>/zuri-v-api` and uploads the code.
Hugging Face then builds the Docker image. Follow it on the Space page under **Logs**.
The build takes about 2-5 minutes.

### 1.4 Configure the Space

On the Space page: **Settings → Variables and secrets**.

| Type     | Name              | Value                                         |
| -------- | ----------------- | --------------------------------------------- |
| Secret   | `HF_TOKEN`        | your **read** token (the one in `.env`)       |
| Variable | `AI_PROVIDER`     | `mock` for now, `hf_space` once it works      |
| Variable | `PROVIDERS`       | `mock` for now, `hf_space` once it works      |
| Variable | `HF_SPACE_ID`     | `zerogpu-aoti/wan2-2-fp8da-aoti-faster`       |
| Variable | `CORS_ORIGINS`    | `http://localhost:5173` for now               |

**Secrets** are hidden after saving and never shown in logs. **Variables** are visible on the Space page.
The Space restarts every time you change one.

### 1.5 Check it

- `https://<hf-username>-zuri-v-api.hf.space/api/health` → `{"status":"ok","provider":"mock"}`
- `https://<hf-username>-zuri-v-api.hf.space/docs` → the API docs

## 2. Frontend on Vercel

1. Sign up at https://vercel.com with **Continue with GitHub** (Hobby plan, free).
2. **Add New → Project** → import the `Zuri_V` repository.
3. Settings on the import screen:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite (detected automatically)
   - **Environment Variables:** `VITE_API_URL` = `https://<hf-username>-zuri-v-api.hf.space`
     (no trailing slash)
4. Click **Deploy**. Note your URL, e.g. `https://zuri-v.vercel.app`.

`VITE_API_URL` is baked into the JavaScript at build time. If you change it later, redeploy
(Deployments → ⋯ → Redeploy) for the change to take effect.

## 3. Connect them (CORS)

Back in the Space's **Variables and secrets**:

| Name                | Value                                                    |
| ------------------- | -------------------------------------------------------- |
| `CORS_ORIGINS`      | `https://zuri-v.vercel.app,http://localhost:5173`        |
| `CORS_ORIGIN_REGEX` | `https://zuri-v(-[a-z0-9-]+)?\.vercel\.app` (optional)   |

Use your real Vercel URL. The regex also allows Vercel's preview deployments
(`zuri-v-git-<branch>-<you>.vercel.app`). If your project has a different name, change
`zuri-v` in it.

Open the Vercel URL. The header should say **Mock provider**. Generate a test video.

## 4. Switch to the real AI

Set `AI_PROVIDER` and `PROVIDERS` to `hf_space` (or `PROVIDERS` to `mock,hf_space` to keep the
mock in the Model menu). After the restart, the header says **Wan 2.2 on Hugging Face**.

Never offer `xai` on a public deployment, and never add `XAI_API_KEY` to the Space: the API has
no login, so any visitor could pick Grok in the Model menu and spend your xAI credit. Use the
xAI provider locally only.

## Updating

- **Frontend:** `git push`. Vercel rebuilds automatically.
- **Backend:** `git push`, then `python scripts/deploy_space.py`.

## Free-tier limits

- **GPU quota:** a public demo shares your daily ZeroGPU quota (a few videos a day) with every
  visitor. When it runs out, visitors see the "Out of GPU quota" message until it refills.
- **Sleep:** a free Space sleeps after 48 hours without visits. The next visit wakes it, which
  takes about a minute; the frontend shows "Can't reach the API" until then.
- **Storage:** the Space's disk is wiped on restart or sleep, so history and videos are temporary.
