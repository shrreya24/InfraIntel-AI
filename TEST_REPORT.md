# InfraIntel AI Test Report

Audit date **4 December 2026**. The original Assignment 3 instructions were reviewed on pages 5–7. Tests used the Windows workspace with Node.js 22.16.0, Python 3.11.18, PostgreSQL 17.12 over TLS, pgvector 0.8.2, and Tesseract 5.5.3.

## Automated test results

| Suite | Command | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Backend regression | npm test, Pytest section | 28 | 0 | 0 |
| Frontend regression | npm test, Node test section | 4 | 0 | 0 |
| Strict Assignment 3 gates | .\.venv\Scripts\python.exe -m pytest -q evaluation\test_compulsory_gates.py | 2 | 7 | 0 |
| **Total** | Standard tests and strict gates | **34** | **7** | **0** |

The normal suite returned exit 0. The strict suite returned exit 1 for R1, R2, R3, R5, R6, R7 and R8. The strict suite asserts recorded outcomes from the live integration run. It does not recreate the corpus itself. The separate Edge run passed 13 browser checks with zero JavaScript runtime errors.

## Startup and test scope

- The first setup retry while a preview was running hit a Windows file lock on a native Lightning CSS binary. Stopping that app released the lock. npm run setup then passed, the frontend rebuilt, and the complete app reached a healthy state under the literal npm start command. The existing document IDs and count matched before and after restart.
- A fresh schema tested the same seed entry point twice. The worker indexed two fictional starter PDFs into four chunks. The repeat seed added zero records.
- Seven fictional public evaluation PDFs uploaded and reached ready through the actual FastAPI routes and real background worker. This included two image-only pages, one ruled table, numbered clauses, and 384-dimensional embeddings.
- Each run used a new scratch schema in the existing Supabase project. Audit cleanup removed only the newly created schemas and their fictional data. No official or existing user document was submitted to Gemini during the audit.
- Headless Edge tested the production-built React app at an emulated 390 px viewport using intercepted fictional API responses. Verified upload busy state, queued and indexed badges, scope options, the example-question button, answer loading, error display and retry, the page-3 citation link, closest-passage display and removal of the fictional fixture. API and database behavior were tested separately with real fixtures.
- A separate original-file probe retrieved identical PDF bytes over HTTP 200 and located the expected DBM phrase on page 3. It found no highlight annotations. The initial predicate looked for a different word than the fixture used. The corrected probe is recorded in results.json.

## RAG evaluation

The question and expected-source key was defined before execution in [fixtures.py](evaluation/fixtures.py). Each model attempted 25 answerable questions, including two effective-date cases with two required sources each, and three unanswerable questions. Both used the same public fictional corpus and product retrieval code.

| Metric | Gemini 3.6 Flash baseline | Gemini 3.5 Flash-Lite active |
|---|---:|---:|
| Hit Rate@5 | 25/25 (100%) | 25/25 (100%) |
| All required sources in the top five | 25/25 | 25/25 |
| End-to-end expected-source citation success | 0/25 (0%) | 23/25 (92%) |
| Citation accuracy among returned factual answers | Unmeasurable (0 returned) | 23/23 (100%) |
| Expected factual answer matched | 0/25 | 23/25 |
| Correct refusals with closest passages | 1/3 (33.3%) | 3/3 (100%) |
| HTTP outcomes over 28 requests | 1 × 200, 17 × 429, 10 × 503 | 27 × 200, 1 × 503 |
| Mean response latency | 22.05 s | 25.13 s |
| P50 response latency | 24.29 s | 25.98 s |
| P95 response latency | 40.56 s | 35.29 s |

A retrieval hit means at least one expected document/page pair was in the actual top five before the evidence threshold. Citation success requires every expected source, including both sources on amendment questions. The 25-question end-to-end denominator includes provider errors and false refusals. Refusal success requires a 200 refusal with closest passages. Latency includes PostgreSQL, local embedding, provider pacing and calls, and error handling during the concurrent audit. It is not a standalone model-speed benchmark.

Flash-Lite missed Q11 because the provider returned HTTP 503. It falsely refused Q12 even though the expected page appeared in the top five. It returned the correct changes and dual citations for Q24 and Q25. These were text-based results and do not verify a server-side effective-amendment rule.

## Role and security tests

| Scenario | Observed outcome |
|---|---|
| Admin upload and metadata | Anonymous HTTP 201 accepted the multipart upload. Required metadata was absent from the stored representation. |
| Pike and Larch engineer scope | Both package directions leaked fictional passages to the Gemini adapter boundary. The app has no actor identity or package binding. |
| Restricted circular and follow-up | Both requests placed the restricted circular at the adapter boundary. The submitted history marker was absent from the prompt because the request schema ignores conversation fields. There is no persistence or policy to validate for historical messages. |
| Head-office workflow | No head-office login or distinct permission context exists. The anonymous list returned all three restricted fixtures. |
| Anonymous direct PDF | HTTP 200 with the restricted test PDF bytes. |
| Direct citation and conversation API | HTTP 404 for both endpoint families. Routes are absent, so these are missing features. |
| Up and down votes and admin feedback | HTTP 404 for all three probes. |
| Host and origin guards | Invalid Host returned HTTP 400. A mutating request with a foreign Origin returned HTTP 403. |
| Database grants and RLS | RLS was enabled on documents and chunks. Supabase anon and authenticated roles lacked SELECT grants on both tables. The privileged app connection still served anonymous HTTP requests. |
| Secrets and dependencies | Found zero candidate credential exposures in 43 checked source, frontend build and log files. Root .env is ignored. npm production dependency audit reported zero findings and pip check found no broken requirements. Git history and a dedicated Python CVE scan were outside the available evidence. |

**Restricted-document leakage count was four intercepted adapter payloads involving three unique fictional documents.** The audit guard prevented all four upstream sends. The guard belongs to the evaluation runner and does not protect the running application.

See [results.json](evaluation/results.json) for each question, source ranking, answer, observed citation, status and latency.

