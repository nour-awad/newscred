# Deploying NewsCred as a public website

The web app (Explore, SPARQL, Recommend, Ask) runs from the files already in the repository: the server loads
`ontology/` + `data/` into memory at start-up, so the host does not need Java, Protégé or a rebuild. Only **Ask**
needs a language model. Locally that stays Ollama; online it uses a hosted, OpenAI-compatible API with a free tier.

| Piece | Choice | Cost |
|---|---|---|
| Host | **Vercel** Hobby (`index.py`, no credit card), or Hugging Face Spaces (`Dockerfile`), or Render (`render.yaml`) | free |
| LLM for Ask | **Google AI Studio Gemini** (`LLM_PROVIDER=gemini`, on the website `gemini-flash-lite-latest` with automatic fallback to other Gemini models when one is overloaded), or Groq (`LLM_PROVIDER=groq`) | free tier |

The API key lives **only** in the host's environment variables. It is never written to a file in this repository
(`.gitignore` already excludes `.env`, `*.key` and `secrets*`).

## 1. Get a free LLM API key (Gemini)

1. Go to Google AI Studio, <https://aistudio.google.com/apikey>, and sign in with a Google account (no card needed).
2. Click **Create API key** and copy it.
3. Do not paste it into any file or commit. You only paste it into Render in step 2.

Alternative: Groq (<https://console.groq.com/keys>) → **Create API Key** (starts with `gsk_`). Then set
`LLM_PROVIDER=groq` instead of `gemini` (default model `llama-3.3-70b-versatile`).

## 2. Deploy on Vercel (recommended, no credit card)

Vercel runs the FastAPI app as a Python function: it finds `app` in the root `index.py` (also named in
`pyproject.toml` under `[tool.vercel]`), installs the dependencies, and bundles `web/`, `ontology/`, `data/`,
`queries/` and `shapes/`. `.vercelignore` leaves out `docs/` (videos, reports) and the local `.venv`.

1. Sign up at <https://vercel.com/signup> with **Continue with GitHub** (Hobby plan, free).
2. **Add New… → Project** → **Import Third-Party Git Repository** (or pick `nour-awad/newscred` if listed) →
   paste `https://github.com/nour-awad/newscred`. Framework preset: leave as detected (FastAPI / Other).
   Leave Build and Output settings empty.
3. Open **Environment Variables** before clicking Deploy and add:
   - `LLM_PROVIDER` = `gemini`
   - `LLM_API_KEY` = your Gemini key
   - `LLM_TEMPERATURE` = `0.2`
4. **Deploy**. After a minute or two the site is live at `https://newscred-<something>.vercel.app`.
5. Every push to `main` redeploys automatically. Changing a variable later needs **Deployments → Redeploy**.

Notes: the first request after a quiet period takes a few seconds while the function starts and loads the graph.
The Ask rate limit is kept in memory per function instance, so on Vercel it is approximate.

Command-line alternative (no GitHub import needed):

```bash
npx vercel login
npx vercel link
npx vercel env add LLM_PROVIDER production     # type: gemini
npx vercel env add LLM_API_KEY production      # paste the key when asked
npx vercel --prod
```

## Alternative: Render (asks for a credit card)

1. Sign in at <https://dashboard.render.com> with GitHub.
2. **New** → **Blueprint** → choose the `nour-awad/newscred` repository (if it is not listed, grant Render access to it,
   or paste the public URL `https://github.com/nour-awad/newscred`). Render reads `render.yaml`.
3. Render asks for `LLM_API_KEY`: paste the Gemini key (or a Groq key after setting `LLM_PROVIDER=groq`). Click **Apply**.
4. Wait for the first build (about 3–5 minutes). The site is then live at `https://newscred-XXXX.onrender.com`.
5. Every push to `main` redeploys automatically.

Free-tier notes: the service sleeps after 15 minutes without visitors, and the first visit afterwards takes about a
minute to wake it. Ask is limited to 8 questions per visitor per minute (`ASK_RATE_LIMIT`) so one visitor cannot use up
the shared free quota.

To switch to Groq later: Render → service → **Environment** → set `LLM_PROVIDER=groq` and replace `LLM_API_KEY`.

## Alternative: Hugging Face Spaces

1. <https://huggingface.co/new-space> → SDK **Docker** → blank template → create.
2. Space **Settings** → **Variables and secrets** → **New secret** `LLM_API_KEY` = the Gemini key.
3. Push this repository to the Space's git remote (`git push https://huggingface.co/spaces/<user>/newscred main`).
   The Space's README needs the front-matter line `app_port: 7860` (the `Dockerfile` already listens on 7860).

Spaces do not sleep as quickly as Render, but each update must be pushed to the Space as well as to GitHub.

## Environment variables

| Variable | Online value | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `ollama` (local default), `groq`, `gemini`, `openai`, `anthropic`, `mock` |
| `LLM_API_KEY` | secret | key for the hosted provider (also read from `GROQ_API_KEY` / `GEMINI_API_KEY`) |
| `LLM_MODEL` | optional | overrides the provider's default model |
| `LLM_FALLBACK_MODELS` | optional | comma-separated models tried when the main one returns 429/5xx or times out (website default for Gemini: `gemini-3.5-flash-lite, gemini-flash-latest, gemini-3.1-flash-lite`; command line: none, so evaluations never mix models) |
| `LLM_TIMEOUT` | optional | seconds per model call (website default 20 for hosted models, otherwise 120) |
| `LLM_TEMPERATURE` | `0.2` | lower than the evaluation default (0.7) for steadier public answers |
| `ASK_RATE_LIMIT` | `8` | Ask requests per visitor per minute; `0` turns the limit off |
| `HOST` / `PORT` | `0.0.0.0` / set by host | where `python -m newscred serve` listens (local default `127.0.0.1:8000`) |

## Local use is unchanged

```bash
python -m newscred serve          # Ollama, http://127.0.0.1:8000
```

To try the hosted model locally, set the variables in your shell only for that session:

```bash
LLM_PROVIDER=groq LLM_API_KEY=<your key> python -m newscred serve
```

The published evaluation numbers (llama3.2:3b via Ollama) are unaffected; answers on the public site come from a
different model and are not evaluation results.
