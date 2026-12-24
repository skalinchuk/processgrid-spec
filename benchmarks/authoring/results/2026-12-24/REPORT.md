# Measured run of 2026-12-24

The third measured run of the authoring benchmark: the CEL arm only, at [revision 2 of the task set](../../README.md#revision-2), with every answer checked by the engine `processgrid` ([the `processgrid` backend](../../README.md#the-processgrid-backend)) instead of the reference checker. It is compared below with the CEL arm of [the run of 2026-12-01](../2026-12-01/REPORT.md), and it is the current baseline of [the committed runs](../runs.json). This report gives the numbers and what lies behind them. It applies no decision rule.

## Contents

- [What ran](#what-ran)
- [What changed since the run of 2026-12-01](#what-changed-since-the-run-of-2026-12-01)
- [The numbers](#the-numbers)
- [Failures](#failures)
- [Threats to validity](#threats-to-validity)
- [Reproducing the numbers](#reproducing-the-numbers)

## What ran

| | |
| --- | --- |
| Task set | revision 2: the 34 tasks of [`tasks/`](../../tasks/) with the 8 tasks of [`revisions/2/`](../../revisions/2/) in place of theirs |
| Language | `cel` (the restricted profile) |
| Checker | the engine `processgrid` 0.1.0a1, wheel SHA-256 `e3ec041d23bc17f0846c3e23b4960a9aca3f7dd707d762b8a8efd98bc717de82`, 5-second deadline per request ([`provenance.json`](provenance.json)) |
| Models, frontier | `claude-fable-5-2`, `gpt-6.3-astra`, `gemini-4-carbon` |
| Models, small | `claude-haiku-5-5`, `gpt-6-luna`, `gemini-3.5-flash-lite` |
| Settings | each vendor's defaults; no temperature, reasoning or system prompt set; at most 16,000 output tokens a call |
| Correction rounds | 3 after the first attempt |
| Cells | 204 (34 tasks × 6 models), all completed; 6 cells of the inexpressible task made no call |
| Calls | 349; none failed; no answer undecided (`PGB007`) |
| Tokens | 2,374,300 input, 323,642 output |
| Spend | US$12.323319; US$91.28 over every run of the benchmark, of a budget of US$150 (this run was capped at US$100 over every run) |
| Measured at | the repository tree in [`provenance.json`](provenance.json), recorded when the run started, 2026-12-24 09:36 to 10:22 UTC |

Model identifiers and prices were read on the day of the run from each vendor's model and pricing pages ([`config.yaml`](config.yaml)). One identifier changed: OpenAI's frontier model is `gpt-6.3-astra`, at the price of `gpt-6.2-astra`, which the run of 2026-12-01 used.

Spend by model: `claude-fable-5-2` US$5.72, `gemini-4-carbon` US$3.21, `gpt-6.3-astra` US$3.06, `gemini-3.5-flash-lite` US$0.18, `claude-haiku-5-5` US$0.09, `gpt-6-luna` US$0.06.

## What changed since the run of 2026-12-01

- **The checker.** Answers are checked by the engine, which implements every static rule of the specification, instead of the reference checker, which implements the rules the tasks turn on. Checked by the engine, the CEL answers of 2026-12-01 change verdict in 46 of 204 cells, all on the 8 tasks revision 2 repairs ([`backend-processgrid.md`](../2026-12-01/backend-processgrid.md)).
- **The task set.** Revision 2 repairs 8 tasks the engine showed to be defective; both checkers agree on every reference, accepted alternative, wrong solution and paired control of revision 2 ([the task set's README](../../README.md#revision-2)). A cell of those tasks is not like for like with the same cell of 2026-12-01; the comparison below is therefore also given over the 26 unchanged tasks.
- **One model.** `gpt-6.3-astra` in place of `gpt-6.2-astra`.
- **The prompt.** The preamble now asks for an expression holding `: ` or ` #` to be quoted in YAML, and the opening paragraph of each guide was reworded.

## The numbers

**P** is the share of tasks solved within the correction rounds; **F** the share solved at the first attempt. Each is computed per model and averaged over the models of a tier. The inexpressible task (`change-add-total-volume`) counts as not solved.

| Tasks | Run | P frontier | F frontier | P small | F small |
| --- | --- | ---: | ---: | ---: | ---: |
| all 34 | 2026-12-24 | 0.970588 | 0.500000 | 0.882353 | 0.441176 |
| all 34 | 2026-12-01 | 0.970588 | 0.519608 | 0.882353 | 0.411765 |
| 26 unchanged | 2026-12-24 | 0.961538 | 0.474359 | 0.871795 | 0.461538 |
| 26 unchanged | 2026-12-01 | 0.961538 | 0.512821 | 0.871795 | 0.461538 |
| 8 revised | 2026-12-24 | 1.000000 | 0.583333 | 0.916667 | 0.375000 |
| 8 revised | 2026-12-01 | 1.000000 | 0.541667 | 0.916667 | 0.250000 |

A frontier average over all tasks rests on 102 cells: one cell is 0.98 points. Over the 26 unchanged tasks (78 cells a tier) frontier P is the same cell for cell; small P is equal in count, not cell for cell: 6 small cells changed verdict, 3 each way (no longer solved: `change-add-retry-and-timeout` with `gemini-3.5-flash-lite`, `create-calibration-schedule-trigger` with `claude-haiku-5-5` and with `gemini-3.5-flash-lite`; now solved: `change-tighten-agent-policy` with `claude-haiku-5-5` and with `gemini-3.5-flash-lite`, `create-freezer-condition-trigger` with `gemini-3.5-flash-lite`). Frontier F is 37 cells against 40: 3 first attempts lost, none gained (`change-route-on-instrument-fault` with `claude-fable-5-2` and with `gemini-4-carbon`, `repair-errors-assign-backoff` with `gpt-6.3-astra` against `gpt-6.2-astra`). Small F is 36 against 36, with 4 cells changed, 2 each way.

Per model, P / F:

| Model | 2026-12-24 | 2026-12-01 |
| --- | ---: | ---: |
| `claude-fable-5-2` | 0.971 / 0.500 | 0.971 / 0.500 |
| `gpt-6.3-astra` (2026-12-01: `gpt-6.2-astra`) | 0.971 / 0.500 | 0.971 / 0.529 |
| `gemini-4-carbon` | 0.971 / 0.500 | 0.971 / 0.529 |
| `claude-haiku-5-5` | 0.882 / 0.441 | 0.912 / 0.441 |
| `gpt-6-luna` | 0.912 / 0.412 | 0.912 / 0.412 |
| `gemini-3.5-flash-lite` | 0.853 / 0.471 | 0.824 / 0.382 |

[`scores.json`](scores.json) has every cell and every number to six places.

**Every frontier cell that was sent was solved**, as in 2026-12-01: the difference from 1 in frontier P is the inexpressible task alone. Of the cells whose first attempt failed, a correction round solved 48 of 48 frontier cells (46 of 46 in 2026-12-01) and 45 of 54 small cells (48 of 57).

## Failures

Every count in this section comes from `uv run --locked authoring-run taxonomy --results ../results/2026-12-24`, run from the runner's directory, which reads only the recordings, and the same command for 2026-12-01.

**First attempts** fail on the schema (`PGS…`, 396 diagnostics in first attempts) and on assertions (`PGB002`, 403), as in every earlier run. No first attempt of any model had a diagnostic inside an expression; over all 349 rounds there were 3 unknown fields (`PGX202`) and one wrong value on a behaviour case (`PGB003`).

**An unquoted `: `.** No answer of this run failed to read as YAML (`PGV001`). In 2026-12-01 the CEL arm had 12 such diagnostics on a plain scalar holding an expression with `: ` (7 of them in first attempts) and 2 in the text of an unquoted template (both first attempts). Since 2026-12-01 the [preamble](../../preamble.md) tells the models to quote a string holding an expression that contains `: ` or ` #`, and the opening paragraph of each guide was reworded; that instruction is the likely cause, though one run cannot separate it from variation between runs.

**The unsolved cells** that made a call are 9, all from small models, as in 2026-12-01 (9): 8 with schema diagnostics and 8 with assertions in their last round, one with another static rule (a cell can have several). With the 6 cells of the inexpressible task, 15 cells are unsolved, as in 2026-12-01.

**A discriminated union no branch matches (`PGS019`).** 8 cells met `PGS019` in some round, against 7 in 2026-12-01; no unsolved cell ended on it in either run (counted from the `check` of each recorded round).

## Threats to validity

- **One run, small differences.** Each cell was run once. Over the 26 unchanged tasks the two runs differ in 13 cells: 3 frontier first attempts, 6 small cells solved and 4 small first attempts, the last two of which cancel in the small tier's averages; a second run could move P and F by a few cells either way.
- **Two things changed at once on the 8 revised tasks:** the tasks and the checker. Their cells are reported apart and are not evidence about either change alone.
- **A changed model.** The OpenAI frontier slot is a newer model at the same price; its cells are not like for like with 2026-12-01.
- **The checker.** Each answer is judged by the engine, whose verdicts on the task set agree with the reference checker's on every solution of revision 2. A verdict it gets wrong would count against the arm; the recordings allow any verdict to be examined again with either backend (`authoring-run compare`).
- **Schema knowledge dominates the failures**, as before, which leaves less of the measurement about expressions.
- **Default settings and cost** as in [the run of 2026-12-01](../2026-12-01/REPORT.md#threats-to-validity).

## Reproducing the numbers

```sh
cd benchmarks/authoring/runner
uv run --locked authoring-run rescore --results ../results/2026-12-24 --bench .. --check
uv run --locked authoring-run taxonomy --results ../results/2026-12-24
```

The first needs the engine's wheel that [`provenance.json`](provenance.json) pins, in `backend-processgrid/wheels/` ([The pin](../../README.md#the-pin)). It re-extracts the files of every recorded answer from the recorded responses, checks them again with the engine and recomputes every number, without calling any model, and fails unless it gives exactly [`scores.json`](scores.json).
