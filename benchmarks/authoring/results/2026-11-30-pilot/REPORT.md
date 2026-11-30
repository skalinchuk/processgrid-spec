# Pilot of 2026-11-30

A short run before the measured run of the same day, with the same six models, languages, correction rounds and prices ([`config.yaml`](config.yaml)) and a spend cap of US$15. Its purposes were to confirm that each vendor's API accepts the runner's requests and to measure the real tokens and cost of a call, so that the cost of the full run could be projected before it started. **It is not part of the measurement:** two tasks are too few to compare the languages, and the full run measured both tasks again.

## What ran

| | |
| --- | --- |
| Tasks | `change-add-total-volume` (expression-heavy; CEL declared inexpressible) and `repair-paths-and-edges` (no expressions) |
| Models | `claude-fable-5-2`, `claude-haiku-5-5`, `gpt-6.2-astra`, `gpt-6-luna`, `gemini-4-carbon`, `gemini-3.5-flash-lite`, each at the vendor's default settings |
| Cells | 36 (2 tasks × 6 models × 3 languages), all completed |
| Calls | 31 (the 2 CEL cells of the inexpressible task per model make none; one correction round) |
| Tokens | 181,779 input, 19,809 output |
| Spend | US$0.907841 |

## What it showed

- All three vendors' APIs accepted the requests; no call was retried or failed.
- Every cell was solved at the first attempt except `gemini-3.5-flash-lite` with JSONata on `repair-paths-and-edges`, solved after one correction round.
- A first call carries about 4,500–8,000 input tokens and returns a few hundred to about 1,000 output tokens.
- `gpt-6.2-astra` reported no reasoning tokens: at its default settings it answers without reasoning. The measured run keeps the vendors' defaults for every model.
- Scaled to 34 tasks, the pilot projected about US$15 for the full run before correction rounds on harder tasks, well inside the cap.

`scores.json` is the runner's output; the repository's verification re-scores it from the recordings.
