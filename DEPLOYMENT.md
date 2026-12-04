# InfraIntel AI deployment

This is a private, shared-key demo on public infrastructure. Use Render Free and Vercel Hobby with approved sample documents. The current app still has the single-workspace permissions documented in FINAL_AUDIT.md. Everyone with the workspace access key can access the same PDFs and manage them. Use a separate dataset or keep the key to yourself if the existing database contains documents a reviewer should not see.

## Before connecting GitHub

The GitHub main branch inspected during preparation included 1,894 local runtime artifacts under .run, including rendered assignment pages and temporary Edge profiles. The prepared local index removes those files from the next commit and .gitignore keeps the originals local. The published main branch and its existing history are separate. Make the repository private while reviewing the exposure and either remove the sensitive history or put the cleaned source in a fresh repository before connecting the deployment. Treat any credential found in a published artifact as exposed and rotate it.

[GitHub guidance for removing sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)

## Render backend

Create a **Web Service** from the cleaned repository. Choose **Python** for the native runtime, **Free** for the instance type, and the branch containing these deployment files.

| Render setting | Value |
|---|---|
| Root Directory | backend |
| Build Command | bash build-render.sh |
| Start Command | bash start-render.sh |
| Health Check Path | /api/health |
| Instance | Free |
| Port | Render-provided PORT. The script defaults to 10000 and binds 0.0.0.0. |

Choose a service name such as **infraintel-ai-shrreya24** and use the exact HTTPS origin that Render assigns. If the example name is available, its origin is **https://infraintel-ai-shrreya24.onrender.com**.

### Render environment

| Variable | Value |
|---|---|
| PYTHON_VERSION | 3.11.18 |
| DATABASE_URL | Your existing Supabase **Session pooler** PostgreSQL URI. Include the correct pooler username, a URL-encoded database password, and ?sslmode=require. |
| GEMINI_API_KEY | Your Gemini Developer API key, kept in Render only. Use the free-tier project. |
| GEMINI_MODEL | gemini-3.5-flash-lite |
| APP_ACCESS_KEY | Generate a random secret of 32 to 256 characters. Keep it in Render and give it only to trusted workspace operators. |
| APP_ALLOWED_ORIGINS | The exact HTTPS Vercel domain, for example https://infraintel-ai-shrreya24.vercel.app. Use a comma-separated list for additional trusted HTTPS origins. |
| APP_ALLOWED_HOSTS | Optional. Comma-separated bare hostnames for extra Render custom domains. Render normally supplies RENDER_EXTERNAL_HOSTNAME for its assigned hostname. |
| GEMINI_REQUESTS_PER_MINUTE | Optional ceiling. Default 5. |
| GEMINI_REQUESTS_PER_DAY | Optional ceiling. Default 30 per UTC day. Set it at or below the free-tier quota available to your project. |
| OCR_LANGUAGE | Leave unset for English. The build includes English trained data. |
| OCR_TIMEOUT_SECONDS | Optional. The start script defaults to 90 for the slower free instance. |

Render supplies PORT and RENDER_EXTERNAL_HOSTNAME; the start script sets APP_ENV, EMBEDDING_BACKEND, OCR_BACKEND, and RUN_EMBEDDED_WORKER. Use dashboard environment values, not a committed .env file. Vercel's environment does not need the database URL, the Gemini key, or the workspace access key.

The start script validates required settings, runs Alembic, retains existing documents, and seeds fictional samples only when the library is empty. Migration 0002 adds a default-false Gemini consent column and the persisted rate-counter table. PDF bytes, document state, and vectors stay in the same Supabase database. The application uses the existing pgvector extension.

[Render FastAPI deployment](https://render.com/docs/deploy-fastapi) · [Python version selection](https://render.com/docs/python-version) · [Supabase Session pooler](https://supabase.com/docs/guides/database/connecting-to-postgres#shared-pooler-session-mode)

## Vercel frontend

Import the cleaned repository into a **Hobby** project for personal, non-commercial use. Select these settings.

| Vercel setting | Value |
|---|---|
| Root Directory | frontend |
| Framework Preset | Vite |
| Node.js Version | 22.x |
| Install Command | npm ci |
| Build Command | npm run build |
| Output Directory | dist |
| VITE_API_BASE_URL | The assigned HTTPS Render origin only, for example https://infraintel-ai-shrreya24.onrender.com. Omit the /api suffix. |

frontend/vercel.json includes the single-page application rewrite and response headers. The browser sends API requests directly to Render over HTTPS. Vercel serves only static assets, leaving uploads and PDF responses out of the Vercel Functions path. Build-time validation requires a bare HTTPS backend origin on Vercel.

If the Vercel domain is not yet assigned, use the planned domain in APP_ALLOWED_ORIGINS, finish creating the two services, then compare both assigned domains with the configured values. Update the Render origin allowlist and redeploy the Vercel bundle if either differs. Treat preview URLs as separate origins and allow only specific trusted ones.

[Vercel Hobby limits](https://vercel.com/docs/plans/hobby) · [Vercel rewrites](https://vercel.com/docs/routing/rewrites)

## Security and free-tier behavior

- The public health endpoint exposes only process readiness once startup completes. The remaining API requires an expiring bearer session obtained with the workspace access key. Sessions are held in memory, so users sign in again after a Render restart or a page reload. Hosted API documentation is disabled. CORS permits only configured origins.
- Existing and newly uploaded PDFs are private from Gemini by default. Sign in and use **Allow Gemini** only for a PDF approved for external processing. Hosted fact questions search approved PDFs for Gemini. An explicitly selected private PDF offers local excerpts or a local summary. A summary of a mixed selection stays local. An authorized operator can revoke sharing with **Disable Gemini**. Keep confidential material out of questions sent to Gemini.
- Hosted PDFs are fetched with authentication and opened in the browser at the cited page. Direct and anonymous PDF requests are denied. Anyone trusted with the shared key can still read the library. This access gate does not implement package roles.
- PostgreSQL counts hosted login, ask, and write traffic and caps actual Gemini attempts across restarts. Any stricter Google quotas still apply. API keys are not placed in the browser or URLs.
- Render Free provides 512 MB RAM and 0.1 CPU. The hosted build excludes PyTorch and runs a quantized ONNX export of the same pinned all-MiniLM-L6-v2 revision. It pools and normalizes to 384 dimensions. API and indexing share the model in one process.
- The OCR wheel includes Tesseract and Leptonica. The build downloads checksum-verified English language data and runs actual OCR and inference checks. The worker runs OCR in a child process with a timeout. This requires neither a system Tesseract installation nor sudo.
- Free Render services sleep after approximately 15 minutes without inbound traffic. Indexing runs while the instance is awake. Supabase preserves queued work and leases recover interrupted jobs on wake. Runtime files are ephemeral, and the model and language data are downloaded at build time.
- The app does not implement the outstanding assignment features in FINAL_AUDIT.md. Deployment does not change the assignment readiness score.

[Render compute plans](https://render.com/docs/compute-plans#web-service-plans) · [Render Free sleep and storage](https://render.com/docs/free#free-web-services) · [Pinned MiniLM ONNX artifact](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/onnx) · [Tesseract Python wheel](https://pypi.org/project/tesserocr/2.13.0/)

## Local development

The existing root npm commands still use the local Vite proxy and Python virtual environment. Keep VITE_API_BASE_URL unset when running locally.

~~~powershell
Set-Location 'D:\rodic'
npm.cmd run setup
npm.cmd test
npm.cmd start
~~~

## Verification completed during preparation

| Check | Observed result |
|---|---|
| Automated tests | 32 backend and 7 frontend tests passed. Zero failures or skips. |
| Frontend production builds | Clean npm ci completed. The Vercel-mode bundle contained the configured HTTPS Render origin. A separate local Vite production bundle also built. |
| Linux build inputs | Both Bash scripts passed syntax checks. pip downloaded all 62 Linux CPython 3.11 x86-64 wheels for the runtime. The Tesseract wheel contained Tesseract and Leptonica. |
| Model and OCR | Actual ONNX inference returned normalized 384-dimensional embeddings, and actual Tesseract read the code 2407 from a synthetic test page. On Windows, peak working set for backend imports and a synthetic 32-item embedding batch was 221 MiB with ONNX and 711 MiB with PyTorch. Cosine agreement across eight test excerpts was 0.988 minimum and 0.992 mean. Render memory, cold starts, and large scanned PDFs still need a live test. |
| Existing database compatibility | A disposable schema on the existing Supabase project verified the migration preserved a fictional PDF byte-for-byte, retained its document ID, and defaulted to private. The embedded worker indexed both that PDF and a newly uploaded PDF. The application schema and existing documents were left intact. |
| Hosted access and Gemini boundary | Anonymous PDF and question requests were rejected, sign-in worked, and the database counter blocked a request over the configured limit. An intercepted Gemini request included only approved excerpts. Private and mixed-document summaries made no provider calls. |
| Git exposure check | An exact-match scan found zero files containing the current configured secret strings in the published text snapshot. The scan does not clear binary browser profiles or previous copies of the published branch. The GitHub cleanup remains required. |

## Live deployment verification

After the deployment starts, visit the backend /api/health and the Vercel URL. Sign in, upload a fictional PDF, wait for indexing, open a citation, and try removing Gemini permission for the selected PDF. Use a synthetic PDF for OCR testing. Confirm a direct unauthenticated PDF request returns 401. Review Render memory during the test. This workspace did not deploy or purchase a service.

