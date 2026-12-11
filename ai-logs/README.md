# AI session logs

Raw transcripts of the Claude Code sessions used to build this project, exported with `/export`.

| File | What |
|---|---|
| `session-1.txt` | The whole build: setup, Part B (baseline, retrieval, routing, eval), Part C (support tool), audits |

Things worth looking at in the log:
- The provider switches (Gemini → Groq) and why.
- The retrieval dry run before spending API calls.
- Hand grading, and the LLM judge disagreeing.
- The `{{ o.items }}` bug found by reading the rendered page.
- The fresh-clone audits.

`AI_NOTES.md` summarises the mistakes and fixes.
