# InfraIntel AI

InfraIntel AI is a local single-user document assistant for project PDFs. Upload a file, wait for **Indexed**, and ask a question. A cited answer links to the relevant page of the original PDF. When the indexed evidence is insufficient, the chat can display the closest passages separately.

## Run locally

The verified environment was Windows x64 with Node.js 22.16.0, Python 3.11.18, Git, and Tesseract 5.5.3 with English data. Windows PowerShell commands for this workspace follow.

~~~powershell
Set-Location 'D:\rodic'
npm.cmd run setup
npm.cmd start
~~~

Before starting, create a free Supabase project, enable pgvector, and create the root .env from .env.example if it does not already exist. Set **DATABASE_URL** to the project’s Session pooler URI, **GEMINI_API_KEY** to the panel’s free-tier Gemini Developer API key, and **GEMINI_MODEL** to the supported free-tier model you want to use. The current default is **gemini-3.5-flash-lite**. The audit compared it with gemini-3.6-flash. Enter the values locally and restart the app after changing them. Use the database password in the URI and percent-encode reserved characters in it.

Open [InfraIntel AI](http://127.0.0.1:5173/). npm start builds the frontend, applies Alembic migrations, queues two fictional starter PDFs if the library is empty, and starts the UI, API, and persistent worker. Existing libraries are preserved. Stop the running app before refreshing npm dependencies on Windows so the browser build tools do not hold native package files open. npm run dev starts the same services with Vite live updates and FastAPI reload.

## Tests and evaluation

~~~powershell
npm.cmd test
.\.venv\Scripts\python.exe -X utf8 -B .\evaluation\run_audit.py
.\.venv\Scripts\python.exe -m pytest .\evaluation\test_compulsory_gates.py
~~~

The evaluation process creates and removes its own temporary schema in the configured Supabase database. It uploads fictional public PDFs for live evaluation and intercepts all restricted-fixture requests at the provider adapter. The strict Assignment 3 gates report unmet requirements and are separate from the ordinary test suite. Use **--offline** for a retrieval-focused audit without contacting Gemini, or **--model gemini-3.5-flash-lite** to compare another verified free-tier model within the evaluation process.

## Architecture and data model

- React with Vite and Tailwind runs in the browser. A Vite proxy forwards API calls to FastAPI on loopback.
- FastAPI and SQLAlchemy store PDFs and leased indexing jobs in the Supabase **documents** table. The **chunks** table stores indexed passage text, page and position, and a 384-dimensional pgvector embedding. Alembic manages the schema.
- PyMuPDF reads the page text. pdfplumber extracts ruled tables, and Tesseract processes image-only pages. Numbered clause headings and structured table chunks are preserved when detected.
- Sentence Transformers runs the pinned **all-MiniLM-L6-v2** model on CPU for cosine retrieval. Gemini synthesizes answers from retrieved excerpts. Broad summaries use page-spanning excerpts and can return local cited highlights during a Gemini outage.
- Uploads are limited to 12 MiB and 150 pages per PDF. The verified OCR language was English. Existing documents would need a deliberate re-index to gain the newer table and clause chunking behavior.

## Assignment 3 audit

The application is a single-user local prototype. Authenticated admin, engineer, and head-office workflows, package filtering before Gemini, document replacement, effective-date amendments, passage highlighting, streaming, conversation history, and feedback remain open. Use fictional or approved public material only when calling the configured external model.

See [Final audit](FINAL_AUDIT.md), [Requirement traceability](REQUIREMENTS_CHECKLIST.md), [Test report](TEST_REPORT.md), [Demo guide](DEMO_GUIDE.md), and [Evaluation evidence](evaluation/results.json).


## Hosted demo

See [DEPLOYMENT.md](DEPLOYMENT.md) for the Render and Vercel settings, hosted access controls, and deployment blockers.
