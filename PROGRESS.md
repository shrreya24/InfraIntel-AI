# InfraIntel AI Progress

## 4 December 2026

- Ran the Assignment 3 audit against the original case-study PDF, pages 5–7.
- Added an isolated fictional evaluation corpus with 25 expected-source questions, three refusal cases, and restricted package and circular canaries.
- Fixed three gaps in existing behavior. Empty workspaces now seed two fictional PDFs, ingestion preserves numbered clauses and ruled tables, and refusals display the closest passages separately.
- Added backend and frontend regression tests and a strict Assignment 3 release gate.
- Reproduced setup and npm start after stopping the prior Windows preview to release its native dependency lock.
- Preserved the existing Supabase document records. Test cleanup affected only newly created fictional schemas.

## Verified results

- Strict assignment score was 2 of 9. The standard test suite had 32 passes, and the strict release gate had 2 passes and 7 failures.
- The active Flash-Lite model reached 100% Hit Rate@5, 92% expected-source citation success and 3/3 correct refusals on the fictional corpus.
- Package restrictions remain unenforced. Four restricted fictional requests reached the adapter boundary and were intercepted by the audit.

## Remaining submission gates

- Role and package authorization before any search, file fetch, or model call.
- Admin metadata, effective-date circular resolution, and atomic replacement of superseded documents.
- Source passage highlighting and stronger per-claim citation validation.
- Streaming, contextual conversations, feedback capture, and admin feedback review.
- An assigned variant, approved official dataset evaluation, Git submission, panel recording, and slides.

The measured status and test counts are in [FINAL_AUDIT.md](FINAL_AUDIT.md) and [TEST_REPORT.md](TEST_REPORT.md).

