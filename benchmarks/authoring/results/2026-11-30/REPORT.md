# Measured run of 2026-11-30

The first measured run of the authoring benchmark: every task of the task set given to six models, two of each of three vendors, in each of the three expression languages. This report gives the numbers and what lies behind them. It applies no decision rule: what the numbers decide is decided elsewhere, by a rule fixed before the run.

> **Corrected on 2026-12-01.** A review of the benchmark found defects in the checker and the task set that change verdicts of this run, and miscounts in the first version of this report. The numbers of [The numbers](#the-numbers) are what this run measured and stay as recorded; [Failures](#failures) is now counted by `authoring-run taxonomy`; [Under the corrected checker](#under-the-corrected-checker) gives what the corrected checker makes of the same recordings. The corrected benchmark was measured again in [the run of 2026-12-01](../2026-12-01/REPORT.md).

## Contents

- [What ran](#what-ran)
- [The numbers](#the-numbers)
- [Where the numbers come from](#where-the-numbers-come-from)
- [Failures](#failures)
- [Under the corrected checker](#under-the-corrected-checker)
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
| Calls | 1,091; none failed |
| Tokens | 6,946,781 input, 1,128,442 output |
| Spend | US$40.561768 recorded (cap US$149); with the [pilot](../2026-11-30-pilot/REPORT.md), US$41.47 |

Model identifiers were pinned from each vendor's model list, and prices from each vendor's pricing page, on the day of the run ([`config.yaml`](config.yaml)). `gemini-4-carbon` is priced at the rate that applies from 2026-12-01 (US$4 and US$20 per million input and output tokens), twice the rate of the day of the run, so its recorded cost is an upper bound.

Spend by model: `claude-fable-5-2` US$19.53, `gemini-4-carbon` US$11.73, `gpt-6.2-astra` US$8.29, `gemini-3.5-flash-lite` US$0.56, `claude-haiku-5-5` US$0.27, `gpt-6-luna` US$0.18.

The run was interrupted once, after 804 calls, when the disk of the machine that ran it filled up, and was continued from its recordings ([`run.log`](run.log), line 806). No recording was damaged. The call in flight at that moment may have been billed without being recorded; it was made again on continuation. Its cost, at most about US$0.15, is not in the spend above.

## The numbers

**P** is the share of tasks solved within the correction rounds; **F** the share solved at the first attempt. Each is computed per model and language and then averaged over the models of a tier. A task a language cannot express counts as not solved for it.

| Language | P frontier | F frontier | P small | F small |
| --- | ---: | ---: | ---: | ---: |
| `cel` | 0.941176 | 0.509804 | 0.823529 | 0.431372 |
| `jsonata` | 0.950980 | 0.539216 | 0.901961 | 0.401961 |
| `jmespath` | 0.882353 | 0.480392 | 0.774510 | 0.411765 |

With three frontier models and 34 tasks, a frontier average rests on 102 cells: one cell is 0.98 points. Frontier P is 96 cells for `cel`, 97 for `jsonata` and 90 for `jmespath`; frontier F is 52, 55 and 49.

Per model, P / F:

| Model | `cel` | `jsonata` | `jmespath` |
| --- | ---: | ---: | ---: |
| `claude-fable-5-2` | 0.941 / 0.529 | 0.971 / 0.529 | 0.882 / 0.471 |
| `gpt-6.2-astra` | 0.941 / 0.500 | 0.971 / 0.559 | 0.882 / 0.500 |
| `gemini-4-carbon` | 0.941 / 0.500 | 0.912 / 0.529 | 0.882 / 0.471 |
| `claude-haiku-5-5` | 0.853 / 0.412 | 0.912 / 0.412 | 0.794 / 0.412 |
| `gpt-6-luna` | 0.882 / 0.441 | 0.912 / 0.412 | 0.824 / 0.382 |
| `gemini-3.5-flash-lite` | 0.735 / 0.441 | 0.882 / 0.382 | 0.706 / 0.441 |

[`scores.json`](scores.json) has every cell and every number to six places.

## Where the numbers come from

**Declared inexpressible tasks.** Four tasks are declared inexpressible in one language ([the task set's README](../../README.md#the-tasks)): one in CEL (`change-add-total-volume`: the profile has no sum or fold) and three in JMESPath (`change-filter-map-items`, `change-wait-for-all-samples`, `create-stale-sample-check`). They are not sent to a model and count as not solved: 3 of the 102 frontier cells of CEL and 9 of JMESPath. Over the cells actually sent, the frontier models solved 96 of 99 in CEL (0.970), 97 of 102 in JSONata (0.951) and 90 of 93 in JMESPath (0.968). Most of the difference between the languages in P is therefore the declarations, not mistakes made in the language.

**Expression-heavy tasks and the others.** Averages over the frontier models:

| Tasks | `cel` P / F | `jsonata` P / F | `jmespath` P / F |
| --- | ---: | ---: | ---: |
| 15 expression-heavy | 0.933 / 0.444 | 1.000 / 0.489 | 0.800 / 0.356 |
| 19 without expressions | 0.947 / 0.561 | 0.912 / 0.579 | 0.947 / 0.579 |

On the tasks without expressions the languages differ only by noise: the material differs only by the guide, and the expressions there are plain paths, the same in every language.

**By family**, frontier P / F: `create` 0.909 / 0.152, 0.909 / 0.152, 0.818 / 0.121; `change` 0.923 / 0.462, 0.949 / 0.513, 0.846 / 0.385; `repair` 1.000 / 0.967, 1.000 / 1.000, 1.000 / 1.000 (in the order `cel`, `jsonata`, `jmespath`). Writing a manifest from nothing is rarely right at the first attempt; repairing one with its diagnostics in hand almost always is.

## Failures

**What the first attempts got wrong.** Most failed first attempts break the schema or an assertion: a member under a name the schema does not have (`suite` for `suites`, `maxDrop` for `maxDrift`, `initialDelay` for `delay`), a member the object may not have (`type` on a `fail`), or a value in another shape than the schema's (a schedule as a bare string). The prompt gives the preamble's summary of the kinds, not their schemas, so a model writing a part of a manifest the preamble does not spell out — the gates of a policy, the back-off of a retry, the options of a schedule trigger — guesses member names and learns the right ones from the diagnostics.

Every count in this section comes from `uv run --locked authoring-run taxonomy --results ../results/2026-11-30`, run from the runner's directory, which reads only the recordings: these are the verdicts of the checker that measured the run.

**Expressions.** Inside the expressions themselves, mistakes were rare: over all 1,091 rounds, 4 unknown fields (`PGX202`) and 11 wrong values on behaviour cases (`PGB003`), all but one in JSONata and all from small models; 2 of the 588 first attempts had such a diagnostic, both in JSONata, and no unsolved cell ended on one. *(The first version of this report counted the 4 unknown fields as type errors and said there was no unknown field.)*

The common expression mistake was in how the expression sits in YAML. Of the 43 diagnostics of a file that could not be read as YAML (`PGV001`), 36 are on a line holding an expression written as a plain, unquoted scalar that contains `: ` — the `? … : …` of a conditional, or the `key: value` of an object built in the expression:

```yaml
storageNote: ${ has(steps.storage.output.note) ? steps.storage.output.note : 'none' }
```

YAML reads the second `: ` as the start of a mapping and the whole file fails. By language: 15 in CEL, 16 in JSONata and 5 in JMESPath, of which 7, 7 and 0 on first attempts. 6 more are the same trap in a template: unquoted text that contains `: ` around an expression (`title: Service the titrator: hardware fault for ${ input.sampleId }`), 1, 2 and 3 by language. The last one is a quoted expression broken by quotes inside it. The diagnostics fixed all but 2, 2 and 1 cells. A rule, a guide line or a diagnostic that says to quote such a value would remove this class. *(The first version put all 43 down to unquoted expressions.)*

**Whether the diagnostics led to a fix.** Of the cells whose first attempt failed, the share solved in a correction round:

| Tier | `cel` | `jsonata` | `jmespath` |
| --- | ---: | ---: | ---: |
| frontier | 44 of 47 (0.936) | 42 of 47 (0.894) | 41 of 44 (0.932) |
| small | 40 of 55 (0.727) | 51 of 61 (0.836) | 37 of 51 (0.725) |

Most fixes came in the first correction round (frontier: 34, 32 and 32 cells).

**The unsolved cells**, by the kinds of diagnostic of their last round (a cell can have several; the cells of a task declared inexpressible made no call):

| Kind | `cel` | `jsonata` | `jmespath` |
| --- | ---: | ---: | ---: |
| declared inexpressible (no call) | 6 | 0 | 18 |
| schema (`PGS…`) | 16 | 11 | 16 |
| assertion (`PGB002`) | 16 | 13 | 15 |
| YAML not readable: `: ` inside an unquoted expression (`PGV001`) | 2 | 2 | 1 |
| no file returned | 0 | 1 | 0 |
| inside an expression (`PGX…`, `PGB003`–`PGB005`) | 0 | 0 | 0 |
| **unsolved cells, all models** | 24 | 15 | 35 |

**A diagnostic that did not help.** No model solved `create-calibration-schedule-trigger` in any language. The schedule of a schedule trigger is a union told apart by `type`; models wrote `kind: cron` with `expression: …`, or a bare cron string. The schema diagnostic for a value that matches no branch of a union (`PGS019`, "is not valid under any of the given schemas") names neither the member that tells the branches apart nor the shapes allowed, and three rounds of it did not lead any model to the right shape. A model that got `type: cron` right was told which member was missing (`cron`) and was one step from a solution when the rounds ran out, and one answer (`claude-haiku-5-5`, `jmespath`, last round) had the exact schedule and failed only on its target. The diagnostic explains many of the failures of this task, not all of them; and part of them were valid schedules rejected by an assertion that compared the whole schedule with the reference, which the corrected task no longer does. *(The first version put every failure of this task down to the diagnostic.)*

## Under the corrected checker

A review after the run found that the checker and the task set judged some answers wrongly. The corrections: sub-second boundaries in the stale-sample task, which the JSONata reference and all six credited JSONata answers got wrong; checks for requirements the prompts state but no check tested; assertions that accept every form the specification allows instead of one; static rules the tasks need (`PGV021` on edges, `PGV023` in JSONata and JMESPath); the submitted manifest's types over the task's; missing outputs reported instead of hidden by the start files. Three tasks also lost a bound on a target that a computed value flows into, because the specification's type rules drop such bounds. And the guides held the answers of four tasks (`create-aliquot-batch-process`, `create-dilution-composite-skill`, `change-route-on-instrument-fault` and, in JSONata, `create-stale-sample-check`), which now hold other examples.

Checked again by the corrected checker, 50 rounds of this run change verdict; the pilot's do not. 49 cells lose a solution: their recorded run stopped at a round the old checker accepted and the corrected one rejects, so their later correction rounds were never played and their outcome is not known. One cell gains one (`change-add-retry-and-timeout`, `gemini-4-carbon`, `jsonata`, in its last round). With the open cells counted as unsolved and as solved:

| Language | P frontier | F frontier |
| --- | ---: | ---: |
| `cel` | 87–96 of 102 | 47 of 102 |
| `jsonata` | 89–98 of 102 | 51 of 102 |
| `jmespath` | 84–90 of 102 | 45 of 102 |

F is exact, since every first attempt was recorded. The lower bounds of P are what `authoring-run rescore` gives at the corrected revision. These recordings cannot give P more precisely; the corrected benchmark was measured again in [the run of 2026-12-01](../2026-12-01/REPORT.md).

## Threats to validity

- **One run, small differences.** Each cell was run once. Between `cel` and `jsonata`, frontier P differs by one cell and frontier F by three. A second run could reorder them; this run cannot tell a difference of one or two cells from sampling noise.
- **The declarations decide much of P.** The task authors judged which tasks a language cannot express. A different task set, with more or fewer tasks of the kinds a language lacks (sums, timestamps, references across scopes inside a filter), would move P by about three points a task.
- **Schema knowledge dominates the failures.** Most failures are about member names the prompt does not give, in every language alike. That adds noise to all three arms equally and leaves less of the measurement about expressions. A run that gave the models the schemas of the kinds a task touches would measure the languages more sharply.
- **Default settings.** Every model ran at its vendor's default settings. `gpt-6.2-astra` reported no reasoning tokens, and the other frontier models may also reason less than they can. More reasoning would likely raise every arm; whether it would change the order is not measured.
- **The guides held answers.** The examples of all three guides were the answers of three tasks, and the JSONata guide's elapsed-time example was the stale-sample task's answer, with its sub-millisecond flaw. It helped every arm on the same tasks, but it measured copying there.
- **The guides.** Each arm's guide was written for this benchmark to the same outline and a comparable length. A guide that serves its language better or worse than the others would shift that arm.
- **Familiarity.** JSONata and JMESPath are public languages that models have seen; the CEL profile restricts CEL in ways a model must learn from its guide. The benchmark measures the combination as a model meets it, not the language alone.
- **The checker.** Each answer is judged by the reference checker. A verdict it gets wrong counts against the arm it falls in. The checker passed every paired control in every language, and the recordings allow any verdict to be examined again.
- **Cost.** Costs are computed from billed tokens and list prices, with `gemini-4-carbon` at its higher price from the day after the run, and are not the vendors' invoices.

## Reproducing the numbers

```sh
cd benchmarks/authoring/runner
uv run --locked authoring-run rescore --results ../results/2026-11-30 --bench .. --check
```

It re-extracts the files of every recorded answer, checks them again and recomputes every number, without calling any model, and fails unless it gives exactly [`scores.json`](scores.json). The repository's verification runs it on every change. When a run must be measured again instead is in [the runner's README](../../runner/README.md#committed-runs).
