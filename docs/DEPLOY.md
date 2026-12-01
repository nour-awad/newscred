# Deploying NewsCred as a public website

The web app (Explore, SPARQL, Recommend, Ask) runs from the files already in the repository: the server loads
`ontology/` + `data/` into memory at start-up, so the host does not need Java, Protégé or a rebuild. Only **Ask**
needs a language model. Locally that stays Ollama; online it uses a hosted, OpenAI-compatible API with a free tier.

| Piece | Choice | Cost |
|---|---|---|
| Host | **Render** free web service (`render.yaml`), or Hugging Face Spaces (`Dockerfile`) | free |
| LLM for Ask | **Groq** (`LLM_PROVIDER=groq`, default model `llama-3.3-70b-versatile`), or Google AI Studio Gemini (`LLM_PROVIDER=gemini`) | free tier |

The API key lives **only** in the host's environment variables. It is never written to a file in this repository
(`.gitignore` already excludes `.env`, `*.key` and `secrets*`).

## 1. Get a free LLM API key (Groq)

1. Go to <https://console.groq.com> and sign in (Google or GitHub account works; no card needed).
2. Open **API Keys** → **Create API Key**, name it `newscred`, copy the key (starts with `gsk_`). It is shown once.
3. Do not paste it into any file, chat or commit. You only paste it into Render in step 2.

Alternative: Google AI Studio (<https://aistudio.google.com/apikey>) → **Create API key**. Then use
`LLM_PROVIDER=gemini` instead of `groq` below (default model `gemini-2.5-flash`).

## 2. Deploy on Render (recommended)

1. Sign in at <https://dashboard.render.com> with GitHub.
2. **New** → **Blueprint** → choose the `nour-awad/newscred` repository (if it is not listed, grant Render access to it,
   or paste the public URL `https://github.com/nour-awad/newscred`). Render reads `render.yaml`.
3. Render asks for `LLM_API_KEY`: paste the Groq key. Click **Apply**.
4. Wait for the first build (about 3–5 minutes). The site is then live at `https://newscred-XXXX.onrender.com`.
5. Every push to `main` redeploys automatically.

Free-tier notes: the service sleeps after 15 minutes without visitors, and the first visit afterwards takes about a
minute to wake it. Ask is limited to 8 questions per visitor per minute (`ASK_RATE_LIMIT`) so one visitor cannot use up
the shared free quota.

To switch to Gemini later: Render → service → **Environment** → set `LLM_PROVIDER=gemini` and replace `LLM_API_KEY`.

## Alternative: Hugging Face Spaces

1. <https://huggingface.co/new-space> → SDK **Docker** → blank template → create.
2. Space **Settings** → **Variables and secrets** → **New secret** `LLM_API_KEY` = the Groq key.
3. Push this repository to the Space's git remote (`git push https://huggingface.co/spaces/<user>/newscred main`).
   The Space's README needs the front-matter line `app_port: 7860` (the `Dockerfile` already listens on 7860).

Spaces do not sleep as quickly as Render, but each update must be pushed to the Space as well as to GitHub.

## Environment variables

| Variable | Online value | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `groq` | `ollama` (local default), `groq`, `gemini`, `openai`, `anthropic`, `mock` |
| `LLM_API_KEY` | secret | key for the hosted provider (also read from `GROQ_API_KEY` / `GEMINI_API_KEY`) |
| `LLM_MODEL` | optional | overrides the provider's default model |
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
