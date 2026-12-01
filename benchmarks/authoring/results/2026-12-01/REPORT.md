# Measured run of 2026-12-01

The second measured run of the authoring benchmark, and the first of its corrected version: every task of the task set given to the same six models as [the run of 2026-11-30](../2026-11-30/REPORT.md), two of each of three vendors, in each of the three expression languages. It is the current baseline of [the committed runs](../runs.json). This report gives the numbers and what lies behind them. It applies no decision rule: what the numbers decide is decided elsewhere, by a rule fixed before the first run.

## Contents

- [What ran](#what-ran)
- [What changed since the run of 2026-11-30](#what-changed-since-the-run-of-2026-11-30)
- [The numbers](#the-numbers)
- [Where the numbers come from](#where-the-numbers-come-from)
- [Failures](#failures)
- [Threats to validity](#threats-to-validity)
- [Reproducing the numbers](#reproducing-the-numbers)

## What ran

| | |
| --- | --- |
| Task set | the 34 tasks of [`tasks/`](../../tasks/): 11 `create`, 13 `change`, 10 `repair`; 15 expression-heavy |
| Languages | `cel` (the restricted profile), `jsonata`, `jmespath` |
| Models, frontier | `claude-fable-5-2`, `gpt-6.2-astra`, `gemini-4-carbon` |
| Models, small | `claude-haiku-5-5`, `gpt-6-luna`, `gemini-3.5-flash-lite` |
| Settings | each vendor's defaults; no temperature, reasoning or system prompt set; at most 16,000 output tokens a call |
| Correction rounds | 3 after the first attempt |
| Cells | 612 (34 tasks × 6 models × 3 languages), all completed |
| Calls | 1,074; none failed |
| Tokens | 6,872,269 input, 1,007,140 output |
| Spend | US$36.681285 recorded, and US$0.801824 held for one call whose outcome is unknown (below); US$78.95 over every run of the benchmark, of a budget of US$150 |
| Measured at | the repository tree in [`provenance.json`](provenance.json), recorded when the run started |

Model identifiers were confirmed in each vendor's model list, and prices read from each vendor's pricing page, on the day of the run; both are those of the run of 2026-11-30 ([`config.yaml`](config.yaml)). `gemini-4-carbon` is billed at US$4 and US$20 per million input and output tokens from 2026-12-01.

Spend by model: `claude-fable-5-2` US$17.63, `gemini-4-carbon` US$9.70, `gpt-6.2-astra` US$8.34, `gemini-3.5-flash-lite` US$0.55, `claude-haiku-5-5` US$0.28, `gpt-6-luna` US$0.19.

The run was stopped once, after 901 calls, when the machine that ran it was short of memory, and was continued from its recordings ([`run.log`](run.log), line 904). No recording was damaged. The call in flight at that moment may have been billed without being recorded: its reservation, the upper bound of its cost, stays counted as spent in [`spend.jsonl`](spend.jsonl), and the call was made again on continuation.

## What changed since the run of 2026-11-30

A review of the benchmark after the first run found defects that made its checker and task set judge some answers wrongly. This run measures the corrected benchmark:

- **The checker** implements the static rules the tasks turn on (`PGV021` on edges, `PGV023` in every language), takes expression types from the submitted manifest rather than the task's cases, and reports an output that was not returned instead of checking the start file in its place.
- **The tasks** test sub-second boundaries in the stale-sample task, check every requirement their prompts state, and accept every form the specification allows (a cron by the times it fires, an optional member by its default) instead of one written form. Three tasks no longer bound a target that a computed value flows into, because the specification's type rules drop such bounds.
- **The guides** no longer hold the answer of any task.
- **Eligibility** is measured on every task and language, not on the expression-heavy tasks only ([`../eligibility/`](../eligibility/)).

The run of 2026-11-30 stays as it was measured; [its report](../2026-11-30/REPORT.md#under-the-corrected-checker) gives what the corrected checker makes of its recordings.

## The numbers

**P** is the share of tasks solved within the correction rounds; **F** the share solved at the first attempt. Each is computed per model and language and then averaged over the models of a tier. A task a language cannot express counts as not solved for it.

| Language | P frontier | F frontier | P small | F small |
| --- | ---: | ---: | ---: | ---: |
| `cel` | 0.970588 | 0.519608 | 0.882353 | 0.411765 |
| `jsonata` | 1.000000 | 0.539216 | 0.941176 | 0.411765 |
| `jmespath` | 0.911765 | 0.480392 | 0.823529 | 0.401961 |

With three frontier models and 34 tasks, a frontier average rests on 102 cells: one cell is 0.98 points. Frontier P is 99 cells for `cel`, 102 for `jsonata` and 93 for `jmespath`; frontier F is 53, 55 and 49.

Per model, P / F:

| Model | `cel` | `jsonata` | `jmespath` |
| --- | ---: | ---: | ---: |
| `claude-fable-5-2` | 0.971 / 0.500 | 1.000 / 0.529 | 0.912 / 0.471 |
| `gpt-6.2-astra` | 0.971 / 0.529 | 1.000 / 0.529 | 0.912 / 0.500 |
| `gemini-4-carbon` | 0.971 / 0.529 | 1.000 / 0.559 | 0.912 / 0.471 |
| `claude-haiku-5-5` | 0.912 / 0.441 | 0.941 / 0.412 | 0.824 / 0.412 |
| `gpt-6-luna` | 0.912 / 0.412 | 0.971 / 0.441 | 0.853 / 0.382 |
| `gemini-3.5-flash-lite` | 0.824 / 0.382 | 0.912 / 0.382 | 0.794 / 0.412 |

[`scores.json`](scores.json) has every cell and every number to six places.

## Where the numbers come from

**Every frontier cell that was sent was solved.** The frontier models solved all 99 cells sent to them in `cel`, all 102 in `jsonata` and all 93 in `jmespath`, each within the correction rounds. The whole difference between the languages in frontier P is therefore the tasks declared inexpressible ([the task set's README](../../README.md#the-tasks)): one in `cel` (`change-add-total-volume`: the profile has no sum or fold) and three in `jmespath` (`change-filter-map-items`, `change-wait-for-all-samples`, `create-stale-sample-check`), which count as not solved: 3 and 9 frontier cells.

**Expression-heavy tasks and the others.** Averages over the frontier models:

| Tasks | `cel` P / F | `jsonata` P / F | `jmespath` P / F |
| --- | ---: | ---: | ---: |
| 15 expression-heavy | 0.933 / 0.444 | 1.000 / 0.511 | 0.800 / 0.356 |
| 19 without expressions | 1.000 / 0.579 | 1.000 / 0.561 | 1.000 / 0.579 |

**By family**, frontier P / F: `create` 1.000 / 0.121, 1.000 / 0.121, 0.909 / 0.121; `change` 0.923 / 0.487, 1.000 / 0.564, 0.846 / 0.385; `repair` 1.000 / 1.000, 1.000 / 0.967, 1.000 / 1.000 (in the order `cel`, `jsonata`, `jmespath`). As in the first run, writing a manifest from nothing is rarely right at the first attempt, and repairing one with its diagnostics in hand almost always is.

## Failures

Every count in this section comes from `uv run --locked authoring-run taxonomy --results ../results/2026-12-01`, run from the runner's directory, which reads only the recordings.

**First attempts** fail mostly on the schema and on assertions, in every language alike: a member under a name the schema does not have, or a value that does not meet a requirement of the prompt. The prompt gives the preamble's summary of the kinds, not their schemas.

**Expressions.** Inside the expressions themselves, mistakes stayed rare: over all 1,074 rounds, 14 unknown fields (`PGX202`; 3 in `cel`, 6 in `jsonata`, 5 in `jmespath`) and 28 wrong values on behaviour cases (`PGB003`; 26 of them in `jsonata`, all on the sub-second cases of the stale-sample task); no first attempt of a frontier model had such a diagnostic, and one of a small model did. 7 first attempts in `jsonata` gave a value of the wrong type where a position requires one (`PGV023`, in `change-filter-map-items` and `create-aliquot-batch-process`), a check the first run did not make in `jsonata`; each was fixed in a correction round.

**YAML.** Of 34 diagnostics of a file that could not be read as YAML (`PGV001`), 27 are on a line holding an expression written as a plain, unquoted scalar that contains `: ` (12 in `cel`, 11 in `jsonata`, 4 in `jmespath`), 5 are the same trap in the text of an unquoted template, and 2 have another cause.

**Whether the diagnostics led to a fix.** Of the cells whose first attempt failed, the share solved in a correction round:

| Tier | `cel` | `jsonata` | `jmespath` |
| --- | ---: | ---: | ---: |
| frontier | 46 of 46 | 47 of 47 | 44 of 44 |
| small | 48 of 57 | 54 of 60 | 43 of 52 |

**The unsolved cells** that made a call, all from small models, by the kinds of diagnostic of their last round (a cell can have several):

| Kind | `cel` | `jsonata` | `jmespath` |
| --- | ---: | ---: | ---: |
| schema (`PGS…`) | 8 | 5 | 7 |
| assertion (`PGB002`) | 8 | 5 | 7 |
| YAML not readable (`PGV001`) | 1 | 0 | 1 |
| inside an expression (`PGX…`, `PGB003`–`PGB005`) | 0 | 1 | 1 |
| **unsolved cells** | 9 | 6 | 9 |

They fall on agent and policy tasks most (`change-tighten-agent-policy` 7 cells, `create-reagent-buyer-agent` 6, `create-peak-evaluation-suite` 4), whose schemas the preamble summarises least. With the declared inexpressible cells, `cel` leaves 15 cells unsolved over all models, `jsonata` 6 and `jmespath` 27.

**A task that changed.** No model solved `create-calibration-schedule-trigger` in the first run; here 17 of its 18 cells are solved. The first run's task compared the schedule with the reference as a whole, and rejected valid schedules written another way; the corrected task compares the times a cron fires.

## Threats to validity

- **One run, small differences.** Each cell was run once. Between `cel` and `jsonata`, frontier P differs by three cells, all declared inexpressible in `cel`, and frontier F by two. A second run could move F by a few cells.
- **The declarations decide P.** The task authors judged which tasks a language cannot express. Here they decide the whole difference in frontier P. A task set with more or fewer tasks of the kinds a language lacks (sums, timestamps, references across scopes inside a filter) would move P by about three points a task.
- **Schema knowledge dominates the failures,** in every language alike, which leaves less of the measurement about expressions. A run that gave the models the schemas of the kinds a task touches would measure the languages more sharply.
- **Default settings.** Every model ran at its vendor's default settings; more reasoning would likely raise every arm, and whether it would change the order is not measured.
- **The guides.** Each arm's guide was written for this benchmark to the same outline and a comparable length, and no longer holds any task's answer. A guide that serves its language better or worse than the others would shift that arm.
- **Familiarity.** JSONata and JMESPath are public languages that models have seen; the CEL profile restricts CEL in ways a model must learn from its guide. The benchmark measures the combination as a model meets it, not the language alone.
- **The checker.** Each answer is judged by the reference checker. A verdict it gets wrong counts against the arm it falls in. It passed every paired control in every language, every reference, accepted alternative and wrong solution of the task set behaves as declared, and the recordings allow any verdict to be examined again.
- **Cost.** Costs are computed from billed tokens and list prices, not the vendors' invoices.

## Reproducing the numbers

```sh
cd benchmarks/authoring/runner
uv run --locked authoring-run rescore --results ../results/2026-12-01 --bench .. --check
uv run --locked authoring-run taxonomy --results ../results/2026-12-01
```

The first re-extracts the files of every recorded answer from the recorded responses, checks them again and recomputes every number, without calling any model, and fails unless it gives exactly [`scores.json`](scores.json). The repository's verification runs it on every change, both at the tree that measured this run and, as long as this run is the baseline, at the current revision ([the runner's README](../../runner/README.md#committed-runs)).
