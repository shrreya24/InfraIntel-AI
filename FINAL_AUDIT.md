# Final Assignment 3 Audit

**Submission readiness: blocked. Two of nine compulsory requirements passed.** InfraIntel AI runs locally with verified PDF ingestion and retrieval, but the current implementation cannot enforce the required access and document lifecycle rules.

I reviewed the [original Rodic assignment PDF](<C:/Users/Shreya S Hole/Downloads/Full Stack Developer Case Study Assignment.pdf>), including Assignment 3 on pages 5–7 and the delivery rules on page 2. The [traceability matrix](REQUIREMENTS_CHECKLIST.md) maps every requirement to code, tests and measured outcomes.

## Release decision

| Priority | Finding | Evidence |
|---|---|---|
| Critical | Package segregation is absent at retrieval and file access | Four restricted fictional payloads reached the model adapter before the audit-specific guard intercepted them. An anonymous request downloaded a restricted fictional PDF with HTTP 200. |
| High | Superseded document content remains accessible | Uploading a corrected version left two ready records. The original fact remained in vector results and the old PDF still returned HTTP 200. |
| High | Effective circular selection is model-dependent | Flash-Lite got both dated examples right and cited the original clause and applicable circular. Upload still lacks amendment bindings and effective dates. There is no application rule for choosing the governing version. |
| High | Role workflows are missing | The application has no authenticated admin, engineer, or head-office workflows. Upload, listing and PDF access share the single-user API. |
| High | Chat and review workflows are incomplete | No streaming, stored history, contextual follow-up, thumbs controls, comments, or admin feedback view. |
| Medium | Citation navigation stops at the page | The link targeted the expected page. The original PDF had no supporting-passage highlight. Generated citations are linked to retrieved passage IDs, but per-claim support is not enforced. |
| Medium | Model availability and evidence selection are inconsistent | The baseline run returned zero factual answers. Flash-Lite improved end-to-end citation success to 92%, with one provider failure and one false refusal. |

## Verified improvements

- Newly indexed PDFs retain ruled table rows in one chunk and preserve detected numbered clause boundaries. The test corpus produced 33 chunks from seven public PDFs with 384-dimensional embeddings. OCR succeeded on both scanned pages.
- A refusal now shows the closest indexed passages separately from supporting citations. With the active model, all three negative cases passed.
- Empty libraries seed two fictional PDFs automatically during startup. An isolated seed-and-worker test confirmed both finish indexing and repeat seeding adds zero records.
- Added front-end citation and closest-passage tests, extra Pytest regressions, and nine strict release gates. The final automated total was **34 passed, 7 failed, 0 skipped**. A separate browser suite passed all 13 checks.

## Measured RAG and security results

The active local model was changed from Gemini 3.6 Flash to free-tier **Gemini 3.5 Flash-Lite** after the comparison. The database URL and API key were preserved. Flash-Lite achieved **100% Hit Rate@5**, **92% end-to-end expected-source citation success** and **100% correct refusal**. Median latency was **25.98 seconds** and P95 was **35.29 seconds**. The baseline achieved 100% retrieval hits, 0% end-to-end citation success and one correct refusal out of three. See [the test report](TEST_REPORT.md) for denominators and both runs.

The security scan reported no exposed configuration secrets in the files examined. RLS and SQL grants were checked separately from HTTP authorization. Restricted source leakage at the provider boundary remains a release blocker even though the audit intercepted all restricted fictional requests before they reached Google.

## Known limitations and pending items

- The verified table fixture was ruled. Borderless or multi-page table preservation and retrieval near the end of chunks larger than the embedding model's context were not validated.
- Clause segmentation recognizes numbered headings such as 4.12.3 within a page. Continuation across pages, exact clause lookup and variant-specific behavior were not validated.
- The evaluation used a small fictional corpus and 25 answerable questions plus three refusal cases. A separate approved Rodic dataset was not located, and existing user PDFs were excluded.
- The assigned variant is **pending**. The original PDF lists options A–D and does not designate one for this workspace.
- Git submission, the 3–5 minute screen recording and the 10–12 slide deck are pending. Requirement R8 is partial because the metrics were produced but have not been shown in a deck.
- The startup verification was on Windows and used an existing Supabase project and credentials. No deployment or billing change was made. Existing database document IDs were preserved.

## Exact start commands

Set the root .env values from .env.example before the first run. The panel can use its own free-tier Gemini API key in GEMINI_API_KEY. The active model is gemini-3.5-flash-lite.

~~~powershell
Set-Location 'D:\rodic'
npm.cmd run setup
npm.cmd start
~~~

Open [InfraIntel AI](http://127.0.0.1:5173/). Use [the demo guide](DEMO_GUIDE.md) for the verified fictional workflow.

