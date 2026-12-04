# InfraIntel AI Demo Guide

Use this as a verified prototype demonstration. The strict Assignment 3 release gates are listed in [REQUIREMENTS_CHECKLIST.md](REQUIREMENTS_CHECKLIST.md).

## Startup and configuration

~~~powershell
Set-Location 'D:\rodic'
npm.cmd run setup
npm.cmd start
~~~

Use a free Supabase project with pgvector enabled and the Session pooler URI. Put the panel’s free-tier Gemini key in root .env under **GEMINI_API_KEY**. Set **GEMINI_MODEL** to the model to demonstrate. Restart after configuration changes. Open [the local app](http://127.0.0.1:5173/).

## Demonstrable flow

1. An empty library starts with two fictional PDFs queued. Let the worker finish, then show the Indexed badge. A non-empty library keeps its existing documents.
2. Select **Sample - Brookfield road specification.pdf** in **Search in** and ask for the compacted WMM thickness. The fixture states **150 mm** on page 1.
3. Open a returned source and confirm it opens the relevant PDF page. Passage highlighting is a separate, currently missing feature.
4. Ask for the founding year of a city that does not appear in the fixture. A grounded refusal displays **Closest passages** separately when retrieval or Gemini can determine insufficient evidence.
5. Ask **Summarize it**. If Gemini is unavailable during that request, the app can display local cited excerpts. Use [the test evidence](evaluation/results.json) to distinguish live model outcomes from this fallback.

## Interview boundaries

- There are no real admin, engineer, or head-office logins. Demonstrate the app only as a local single-user prototype using fictional documents.
- Do not demonstrate package segregation, superseded-source removal, dated amendment resolution, highlighting, streaming, contextual chat, or feedback as completed features.
- Reproduce the benchmark with the command below. Use **--offline** if cloud quota is unavailable and label the resulting run as retrieval-only.

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -B .\evaluation\run_audit.py
~~~

The assignment also calls for a repository link, a 3–5 minute recording and a 10–12 slide deck. These submission artifacts remain pending.

