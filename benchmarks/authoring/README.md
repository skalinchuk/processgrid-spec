# Authoring benchmark

How reliably does an AI model write correct ProcessGrid manifests, and how does that depend on the language of the expressions inside `${ … }`? This benchmark measures it for three candidate languages: the restricted CEL of [the expression profile](../../profiles/expression-cel.md), JSONata and JMESPath. Each language is an **arm**. Every arm gives a model the same material — the same preamble, the same task, the same starting files — except the guide to its expression language.

The benchmark is informative, like everything under [`benchmarks/`](../README.md): a result never defines or changes what a manifest means.

## Contents

- [Layout](#layout)
- [What a model is given](#what-a-model-is-given)
- [The format of a task](#the-format-of-a-task)
- [Wrong solutions and paired controls](#wrong-solutions-and-paired-controls)
- [The families](#the-families)
- [The tasks](#the-tasks)
- [Revisions of the task set](#revisions-of-the-task-set)
- [Eligibility of a checker](#eligibility-of-a-checker)
- [The processgrid backend](#the-processgrid-backend)
- [The language guides and their fairness](#the-language-guides-and-their-fairness)
- [Adding a task](#adding-a-task)
- [Testing the task set](#testing-the-task-set)
- [Results](#results)

## Layout

```text
benchmarks/authoring/
  README.md                       this file
  task.schema.json                the schema of task.yaml
  expect.schema.json              the schema of expect.yaml
  preamble.md                     what every prompt starts with, in every arm
  guides/cel.md                   the language guide of each arm: the only text that differs between arms
  guides/jsonata.md
  guides/jmespath.md
  tasks/<family>/<task-id>/
    task.yaml                     the task and its checks
    prompt.md                     the request, the same in every arm
    start/                        the package the model starts from, by package-relative path
    solutions/<language>/         the reference solution: exactly the files of `outputs`
    wrong/<name>/<language>/      a plausible wrong solution
    wrong/<name>/expect.yaml      the check that must reject it
  revisions/<n>/<family>/<task-id>/   a task as revision n of the task set changes it, laid out as under tasks/
  tests/                          tests of the task set that need no checker
  checker/                        the reference checker (Python)
  checker-ts/                     the checker of the paired controls in TypeScript
  backend-processgrid/            the processgrid backend of the checker: a uv project that pins the engine
  runner/                         the runner: prompts models, checks their answers, scores the results
  results/                        what the checkers and the runner produced
```

`<family>` is `create`, `change` or `repair`; `<language>` is `cel`, `jsonata` or `jmespath`.

## What a model is given

A prompt is assembled, in this order, from:

1. [`preamble.md`](preamble.md): what a manifest is, its kinds, where expressions go and which scopes they read, the plain paths that read the same in every language, and how to return files: one fenced block per file, the opening fence followed by `path=` and the package-relative path. It contains no expression syntax beyond plain paths.
2. The guide of the arm, [`guides/<language>.md`](guides/).
3. The task's `prompt.md`. A prompt is written without the syntax of any expression language: it says what an expression must do in words, never how. A repair prompt quotes diagnostics, whose replacements may hold plain paths and nothing else.
4. Every file under the task's `start/`, each in a fenced block with its path, as the model would return it.

When the files a model returns do not solve the task, the next round gives it the diagnostics of the checker; a diagnostic of an assertion or a behaviour case carries the `because` of that check.

## The format of a task

`task.yaml` is validated by [`task.schema.json`](task.schema.json), which is inside the [type profile](../../profiles/json-schema-profile.md) like every schema of the repository:

```sh
uv run --project tools pgspec validate --schema benchmarks/authoring/task.schema.json benchmarks/authoring/tasks/*/*/task.yaml
```

| Member | Meaning |
| --- | --- |
| `id` | The identifier, equal to the name of the directory. |
| `family` | `create`, `change` or `repair`, equal to the name of the directory above. |
| `title` | One line. |
| `difficulty` | `easy`, `medium` or `hard`, as judged when the task is written; for reporting only. |
| `kinds` | The manifest kinds of the files returned. |
| `expressions` | Whether the task turns on expressions: solving it needs expressions in the language of the arm, beyond plain paths. |
| `features` | Optional: what the expressions exercise — branch conditions, step inputs, outputs, trigger filters and mappings, wait conditions, filters, aggregations, optional fields, unions, timestamps, templates — for reporting by feature. |
| `outputs` | The package-relative paths of the files the model returns. The checker checks exactly these, with the start files for every other path. |
| `inexpressible` | Optional: the languages that cannot express the task. They have no reference solution, and the task counts as not solved for them. |
| `checks.assertions` | Structural assertions, at least one. |
| `checks.behaviour` | Behavioural tests of expressions; required when `expressions` is true. |

**Validity** needs no entry: it is always checked. The files are read and validated against the schemas of the specification, references are resolved inside the package of the task, and every `${ … }` is parsed and checked against the types of its scope.

**An assertion** names a `file` of `outputs`, a JSON `pointer` into it as JSON data, an `op`, a `value` for the operators that take one, and `because`, one line that is shown to the model when the assertion fails:

| `op` | Holds when the value at the pointer |
| --- | --- |
| `exists` | exists. |
| `absent` | does not exist. |
| `equals` | is equal to `value`, as JSON data: numbers by value, a boolean never equal to a number, objects member by member. With `default`, the value the specification gives the member when it is absent, an absent member holds when `default` equals `value`. |
| `contains` | is an array with an item equal to `value`, or a string that contains the string `value`. |
| `matches` | is a string that the regular expression `value` matches somewhere; a pattern of the [portable subset](../../profiles/json-schema-profile.md#portable-regular-expressions), anchored with `^` and `$` where the whole string is meant. |
| `count` | is an array with `value` items, or an object with `value` members. |
| `accepts` | is a type, a schema of the [type profile](../../profiles/json-schema-profile.md) whose references are resolved in the package, that accepts the JSON value `value`. |
| `rejects` | is a type that rejects the JSON value `value`. |
| `cron` | is a cron expression of the specification ([`schedule`](../../docs/manifests/trigger.md#schedule)) that fires at the same minutes, hours and days as the cron expression `value`. |
| `reference` | is a reference `name@range` to the manifest that `value` names, with a range that admits the same released versions as the range of `value`. |

The last four test what a value means where the specification allows several ways to write it. A contract that the prompt states — the members of an input, their types, their bounds and patterns — is tested with `accepts` and `rejects` on values the prompt allows and values it forbids, including the boundaries, never by comparing the schema as text: `minimum: 0` and `exclusiveMinimum: -1` are the same integer bound. A cron expression is tested by its times, so `1-5` and `1,2,3,4,5` are the same days. "Any 1.x version" is tested with `reference`, so `^1`, `^1.0`, `~1` and `>=1.0.0 <2.0.0` all pass and `1.0.0` does not. An object is asserted member by member, not as a whole, wherever the specification allows optional members beside the required ones, such as the `message` of a typed failure.

Assertions are written so that every right solution passes them: where the model may choose a form, such as `2m` or `120s`, the assertion admits each; where a value is an expression that is a plain path, it is matched with a pattern that allows any spacing. An expression in the language of the arm is never asserted as text; it is tested by its behaviour.

**A behaviour entry** names a `file` and a `pointer` to a string that is a whole value or a template, the `types` of the scopes it reads (a schema of the type profile for each of `input`, `state`, `steps`, `trigger` or the name of a map item), and its `cases`. Each case gives the values of the scopes in `scope` and either `expect`, the value the string must give, compared as JSON data, or `error: true` when evaluating it must fail; `because` says why a case is there when it is a boundary or a trap. The checker evaluates the string in the language of the arm with the values of each case. The cases cover the domain the types and the prompt declare, including the boundaries a shortcut gets wrong: a value equal to a limit, an absent optional field, an empty string, an empty list, a list of exactly one item, times with different offsets. The `types` are given in the task, not derived, so that a behaviour entry can be run without the rest of the package.

A solution **solves** the task only when every check passes: validity, every assertion, and every case of every behaviour entry.

## Wrong solutions and paired controls

Each task has at least one plausible wrong solution under `wrong/<name>/<language>/`, holding the files of `outputs` that differ from the reference; its `expect.yaml`, validated by [`expect.schema.json`](expect.schema.json), names the check that must reject it:

```yaml
check: behaviour          # validity, assertions or behaviour
because: A total of exactly 50000 cents needs no approval.
```

An `expect.yaml` may also name the `code` of a diagnostic the check must report, and its `pointer`, when the mistake breaks a rule of static validation; the reference checker's test of the task set holds it to that.

A task may also have **accepted alternatives**, `alternatives/<name>/<language>/`, laid out like a wrong solution: other right answers that a check written too narrowly would reject, such as a cron expression written with a list instead of a range, or a typed failure with its optional message. Their `expect.yaml` says `check: none`, and no check may reject them. Every task's neighbouring wrong solutions show that the check that admits them still rejects what is wrong.

A wrong solution is written for each language where the mistake can be made; some exist in one language only, such as a JSONata filter that gives one item instead of a list of one, or a CEL read of an optional field without `has()`.

Every task whose reference solution holds an expression — any `${ … }` in a file of `outputs`, a plain path included, whether or not the task has `expressions: true` — has the **paired control** `wrong/misspelt-field/<language>/` for every language it does not declare inexpressible. It differs from the reference solution only by one misspelt field name inside one expression, in a string that a behaviour entry tests, and its `expect.yaml` says `check: validity` and `field`, the misspelt name. A language's checker passes the pair when it reports no diagnostic on the reference solution and a diagnostic naming the misspelt field on the wrong one, before evaluating anything.

## The families

- **create** — write new manifests from a description. The starting package holds what the new manifest refers to: skills, processes, types, prompts, datasets.
- **change** — change an existing manifest as asked, and nothing else: add a manager's approval before payments above a limit, add a filter to a trigger, summarise readings in an output, rename steps, tighten the policy of an agent.
- **repair** — the starting manifests are invalid, and the prompt gives their diagnostics in the [diagnostic format](../../docs/conventions.md#diagnostics) of the specification, with codes of the registry [`diagnostic-codes.json`](../../schemas/common/diagnostic-codes.json) and pointers, together with the intent of their author where the diagnostics alone leave the correction open. The schema diagnostics (`PGS`) are those `pgspec validate` reports for the start files; the diagnostics of static rules (`PGV`) and of expressions (`PGX`) follow the catalogue of [static validation](../../docs/validation.md#the-catalogue) and the [expression profile](../../profiles/expression-cel.md#codes). A manifest that violates its schema takes part in no other rule ([How the rules are applied](../../docs/validation.md#how-the-rules-are-applied)), so a start file has either schema diagnostics or others, never both. Start files of repair tasks hold no expression beyond plain paths, so that they are the same in every arm.

The tasks use the laboratory of the specification's own examples — samples, instruments, freezers, reagents, spectra, quality control — with examples invented for the benchmark.

## The tasks

34 tasks in each [revision](#revisions-of-the-task-set): 11 create, 13 change and 10 repair; 15 turn on expressions, and the reference solutions of 23 hold an expression, a plain path at least. Every kind of manifest but `Package` is written in at least one task.

| Task | Family | Kinds | Difficulty | Expressions | Inexpressible |
| --- | --- | --- | --- | --- | --- |
| [`create-aliquot-batch-process`](tasks/create/create-aliquot-batch-process/task.yaml) | create | Process | hard | yes | — |
| [`create-calibration-schedule-trigger`](tasks/create/create-calibration-schedule-trigger/task.yaml) | create | Trigger | easy | no | — |
| [`create-dilution-composite-skill`](tasks/create/create-dilution-composite-skill/task.yaml) | create | Skill | medium | yes | — |
| [`create-freezer-condition-trigger`](tasks/create/create-freezer-condition-trigger/task.yaml) | create | Trigger | medium | yes | — |
| [`create-instrument-alarm-trigger`](tasks/create/create-instrument-alarm-trigger/task.yaml) | create | Trigger | medium | yes | — |
| [`create-peak-evaluation-suite`](tasks/create/create-peak-evaluation-suite/task.yaml) | create | EvalSuite | medium | no | — |
| [`create-reagent-buyer-agent`](tasks/create/create-reagent-buyer-agent/task.yaml) | create | Agent | medium | no | — |
| [`create-release-policy`](tasks/create/create-release-policy/task.yaml) | create | Policy | easy | no | — |
| [`create-sample-intake-process`](tasks/create/create-sample-intake-process/task.yaml) | create | Process | medium | yes | — |
| [`create-staging-environment`](tasks/create/create-staging-environment/task.yaml) | create | Environment, Connection | easy | no | — |
| [`create-stale-sample-check`](tasks/create/create-stale-sample-check/task.yaml) | create | Process | medium | yes | jmespath |
| [`change-add-drift-gate`](tasks/change/change-add-drift-gate/task.yaml) | change | Policy | medium | no | — |
| [`change-add-payment-approval`](tasks/change/change-add-payment-approval/task.yaml) | change | Process | hard | yes | — |
| [`change-add-qc-summary`](tasks/change/change-add-qc-summary/task.yaml) | change | Process | hard | yes | — |
| [`change-add-retry-and-timeout`](tasks/change/change-add-retry-and-timeout/task.yaml) | change | Process | easy | no | — |
| [`change-add-storage-lookup-element`](tasks/change/change-add-storage-lookup-element/task.yaml) | change | Skill | hard | yes | — |
| [`change-add-total-volume`](tasks/change/change-add-total-volume/task.yaml) | change | Process | medium | yes | cel |
| [`change-add-urgent-request-filter`](tasks/change/change-add-urgent-request-filter/task.yaml) | change | Trigger | medium | yes | — |
| [`change-filter-map-items`](tasks/change/change-filter-map-items/task.yaml) | change | Process | medium | yes | jmespath |
| [`change-promote-canary`](tasks/change/change-promote-canary/task.yaml) | change | Environment | easy | no | — |
| [`change-rename-steps`](tasks/change/change-rename-steps/task.yaml) | change | Process | easy | no | — |
| [`change-route-on-instrument-fault`](tasks/change/change-route-on-instrument-fault/task.yaml) | change | Process | hard | yes | — |
| [`change-tighten-agent-policy`](tasks/change/change-tighten-agent-policy/task.yaml) | change | Agent | easy | no | — |
| [`change-wait-for-all-samples`](tasks/change/change-wait-for-all-samples/task.yaml) | change | Process | medium | yes | jmespath |
| [`repair-agent-and-prompt-skill`](tasks/repair/repair-agent-and-prompt-skill/task.yaml) | repair | Agent, Skill | medium | no | — |
| [`repair-condition-types`](tasks/repair/repair-condition-types/task.yaml) | repair | Process | medium | yes | — |
| [`repair-end-step-and-state`](tasks/repair/repair-end-step-and-state/task.yaml) | repair | Process | easy | no | — |
| [`repair-environment-effects`](tasks/repair/repair-environment-effects/task.yaml) | repair | Environment | easy | no | — |
| [`repair-errors-assign-backoff`](tasks/repair/repair-errors-assign-backoff/task.yaml) | repair | Process | medium | no | — |
| [`repair-misnamed-routes`](tasks/repair/repair-misnamed-routes/task.yaml) | repair | Process | easy | no | — |
| [`repair-paths-and-edges`](tasks/repair/repair-paths-and-edges/task.yaml) | repair | Process | medium | no | — |
| [`repair-policy-gates`](tasks/repair/repair-policy-gates/task.yaml) | repair | Policy | medium | no | — |
| [`repair-process-schema-errors`](tasks/repair/repair-process-schema-errors/task.yaml) | repair | Process | easy | no | — |
| [`repair-schedule-trigger`](tasks/repair/repair-schedule-trigger/task.yaml) | repair | Trigger | easy | no | — |

Four tasks are declared inexpressible in one language, and count as not solved there:

- `change-add-total-volume`, in CEL: the profile has no sum and no fold ([Not expressible in this profile](../../profiles/expression-cel.md#not-expressible-in-this-profile)), and the package has no skill that adds, by the design of the task.
- `create-stale-sample-check`, in JMESPath: it has no timestamps, and times with different offsets do not compare as strings.
- `change-filter-map-items` and `change-wait-for-all-samples`, in JMESPath: inside a filter only the current item is visible, so an item cannot be compared with a field of the input or of the state, and JMESPath has no root reference or `let`.

No task was bent to make a language able to express it: each asks for what a laboratory process needs, and a language that cannot say it is recorded as such.

## Revisions of the task set

The task set is versioned by **revisions**, so that a task can be corrected without changing what a committed run measured.

- **Revision 1** is the task set under `tasks/`.
- **Revision `n`**, from 2 on, is revision `n - 1` with the task directories under `revisions/<n>/<family>/<task-id>/`. Each is a whole task directory, laid out as under `tasks/`, that replaces the task of the same identifier in revision `n - 1`, or adds a task when that revision has none of the identifier. A task keeps its family. The revisions are numbered from 2 without a gap, and each changes at least one task. Under `tasks/` and under `revisions/<n>/` there is nothing but the directories of the families, and in each family nothing but task directories, each holding `task.yaml`; nothing is passed over, so a task directory whose `task.yaml` is missing or misnamed is an error, not a task the revision leaves unchanged. The checker, the TypeScript checker and the runner refuse any other layout.
- **Nothing is changed in place.** Once a run has measured a revision, the files under `tasks/` and under the directory of that revision stay as they are; a correction of a task is a new revision. A committed run therefore replays on the current checkout as on its own tree.
- **A run names the revision it measures** in its configuration, as `task_set` ([the runner](runner/README.md#configuration)). The runner records it in the configuration of `run.json`, builds the prompts and checks the answers with the tasks of that revision, re-scores and compares the run with the same revision, and continues a run only with the revision it started with. A configuration or a recorded run that names none is of revision 1: every run committed before revisions existed measured it.
- **The checker** judges a revision with `authoring-check task-set --revision N`, by default the latest, and names it in its summary line and in the table it writes. The [eligibility tables](#eligibility-of-a-checker) of the paired controls are kept for every revision: `authoring-check expressions` and `authoring-check eligibility` take `--revision N` too, and so does the TypeScript checker (`checker-ts eligibility --revision N`), which resolves the revisions by the same rules; the runner, both checkers and the TypeScript checker are tested on one set of layouts, [`tests/fixtures/revision-layouts.json`](tests/fixtures/revision-layouts.json), so that their readings of a revision cannot drift apart.
- **The tests** of the task set (`tests/` and the checker's `tests/test_task_set.py`) check every task directory of every revision.

### Revision 2

Revision 2 repairs the eight tasks that the engine of the [`processgrid` backend](#eligibility-of-the-engine) showed to be wrong in revision 1. Each is fixed at its cause, in the task; no check of a checker was loosened.

| Task | What revision 2 changes |
| --- | --- |
| `change-add-drift-gate`, `create-peak-evaluation-suite`, `create-release-policy`, `repair-policy-gates` | The dataset `evals/spectra.jsonl` of the start files gives every expected output its required `explanation`, so that it is a value of the output type of `spectrum-reader` (`PGV110`). Nothing else changes. |
| `change-promote-canary` | The start files hold the process `report-results` and the connection `report-model` that the environment names (`PGV015`). |
| `repair-environment-effects` | The start files hold the process `sample-intake` that the environment names (`PGV015`). The diagnostics of the prompt are now exactly those of the start files. |
| `create-instrument-alarm-trigger` | Every behaviour case gives the `publishedAt` of the context of an event, and the types of the behaviour entry declare it. |
| `change-add-urgent-request-filter` | As `create-instrument-alarm-trigger`; and the input of the process `urgent-request` and of its skill `book-urgent-slot` declares `priority` as a string, so that the priority, or `routine` when the request leaves it out, can be passed on: in CEL that value has the type `string` ([Operators and calls](../../profiles/expression-cel.md#operators-and-calls)). |

The prompts, the reference solutions, the alternatives and the wrong solutions are those of revision 1, and so are the other 26 tasks. The reference checker gives every reference solution, alternative and wrong solution of both revisions the same verdict.

**Comparing runs across revisions.** A run on revision 2 and the runs of 2026-11-30 and 2026-12-01, which measured revision 1, gave a model the same text for 26 of the 34 tasks, and their per-task results for those tasks compare like for like, with the same checker. For the eight tasks of the table they do not: a model was shown other start files (the four tasks of the dataset, the two of environments and `change-add-urgent-request-filter`) or was checked against other behaviour cases (the two event triggers), and with the `processgrid` backend no CEL answer to `change-add-urgent-request-filter` could be valid in revision 1. A per-task comparison of one of these tasks between the revisions is not like for like, and an aggregate over the whole task set (the shares F and P of a language) mixes eight such tasks; compare aggregates across revisions over the 26 unchanged tasks, or not at all. With the reference checker, every reference solution, alternative and wrong solution of the eight tasks has the same verdict in both revisions; that says the checks agree on these members, not that every answer would be judged alike.

## Eligibility of a checker

The paired controls decide whether a checker of an expression language can serve the benchmark. The rule is:

> A candidate is eligible only if a checker … runs in both Python and TypeScript on paired controls for every benchmark task, the correct solution (no diagnostic allowed) and the seeded wrong-field-name solution (a diagnostic naming the misspelt field required), and passes every pair in both. Results are recorded per ecosystem and per checker; a cell that was not measured stays open and counts as not eligible.

The eligibility table of each ecosystem has one cell for every task of a revision of the task set in every language: 34 tasks and 3 languages, 102 cells. The tables of revision 1, [`results/eligibility/python.json`](results/eligibility/python.json) and [`results/eligibility/typescript.json`](results/eligibility/typescript.json) with the jobs [`results/eligibility/expression-jobs.json`](results/eligibility/expression-jobs.json), are kept as they were first written, from `tasks/` and naming no revision. The tables of revision `n`, from 2 on, are in `results/eligibility/revision-<n>/`, with the same three files, each naming its revision (`revision`): for revision 2, [`python.json`](results/eligibility/revision-2/python.json), [`typescript.json`](results/eligibility/revision-2/typescript.json) and [`expression-jobs.json`](results/eligibility/revision-2/expression-jobs.json). Revision 2 is the revision the baseline run measured, so its tables are the evidence that stands for it. The cells are enumerated from the task directories, never from the expression jobs, so a task cannot drop out of the table by having no jobs. Each cell is exactly one of:

| Category | When | How it counts (proposed) |
| --- | --- | --- |
| `pair` | The reference solution holds an expression and the task has its control `wrong/misspelt-field/<language>/`. | Measured: a pass counts for the language, a failure against it. |
| `missing` | The reference solution holds an expression, but the control is missing. | Against eligibility: the cell should have been measured and was not. `authoring-check eligibility` and `checker-ts eligibility` fail while any cell is missing. |
| `inexpressible` | The task declares the language inexpressible: there is no reference solution, so there is nothing to pair. | Not applicable: reported apart, and proposed not to count against eligibility. |
| `no-expression` | No file of `outputs` of the reference solution holds a `${`, so there is no field to misspell. | Not applicable: reported apart, and proposed not to count against eligibility. |

The last column is a proposal, pending a decision by the maintainers: read literally, the last sentence of the rule makes every cell that was not measured count as not eligible, and the two not-applicable categories are cells that cannot be measured rather than cells left open. Until the decision, the summary of each table gives the number of cells of every category beside the pairs passed, so that either reading can be applied to it, and its `allPassed` holds when there is a pair, every pair passed and no cell is missing. The counts of the committed tables, the same in both ecosystems and in both revisions:

| Language | Cells | Pairs (passed) | Missing | Inexpressible | No expression |
| --- | --- | --- | --- | --- | --- |
| CEL | 34 | 22 (22) | 0 | 1 | 11 |
| JSONata | 34 | 23 (23) | 0 | 0 | 11 |
| JMESPath | 34 | 20 (20) | 0 | 3 | 11 |

The 22 CEL pairs of revision 2 are the 22 paired controls that `authoring-check task-set --language cel --revision 2` judges with either backend (33 reference solutions, 8 alternatives, 105 wrong solutions and 22 pairs, no disagreement, none undecided). Revision 2 has the same 654 expression jobs as revision 1 except 42, all of `create-instrument-alarm-trigger` and `change-add-urgent-request-filter`, whose scopes now declare `publishedAt` and the priority as a string; no cell has another category or outcome, in either ecosystem. The Python and TypeScript columns of each revision agree cell by cell, in category and outcome, and in every count: `tests/test_eligibility_tables.py` fails on any difference, as on a revision of the task set without its tables or a table without a cell for each of its tasks, and `scripts/verify.sh benchmarks` regenerates the files of every revision, says which revisions and how many files it compared, and fails when a file differs.

## The processgrid backend

The checker has a **backend**, what decides validity and the behaviour of expressions: `reference`, the checker itself (the default, and the one every committed run is replayed with), or `processgrid`, the Python engine of that name. The engine serves the CEL arm only; a run with the `processgrid` backend checks the JSONata and JMESPath arms with the reference checker. The structural assertions are always the checker's own: they belong to the benchmark, not to the specification.

```sh
cd checker
uv run authoring-check TASK-DIR --language cel --backend processgrid
uv run authoring-check task-set --language cel --backend processgrid [--out FILE]
uv run authoring-check engine        # the pin, and whether the engine can be used here
```

With the `processgrid` backend a solution is checked so:

- **Validity.** Every file of the package, the manifests included, is given to the engine as a file of `given.files` of a validation case, so that the engine reads the manifests itself. The descriptor at the root, `processgrid.yaml`, is one of those files: given as a file it is the package's descriptor, exactly as one embedded would be, and one that cannot be read is a reading error ([the format of validation cases](../../conformance/README.md)). Nothing is given in `given.manifests`. The engine's diagnostics, in the [diagnostic format](../../docs/diagnostics.md) of the specification, are the diagnostics of validity, and the check passes when none is an error.
- **Behaviour.** The engine gives every place of a manifest that holds expressions with the schema of each variable as static validation derives it there. The string a behaviour entry names is found in the innermost place that holds it, and each case is evaluated by the engine as an expression case: of the form `member` when the string is the value of a member inside the place, of the place's form otherwise, with the variables the case gives, typed by the place (the task's `types` stand in for a variable whose type the engine does not know) and `steps` narrowed to the steps the case gives. The values of a case must fit those types (`PGB005` otherwise), as with the reference checker, and whether they fit is the engine's decision (`admits` below); an outcome `type-error` is `PGB005`, `evaluation-error` is `PGB004` unless the case expects an error, `absent` and a wrong value are `PGB003`. An entry on a string whose expression the engine rejected in validation is not run again.

### The protocol

The project [`backend-processgrid/`](backend-processgrid/) installs the engine in an environment of its own and provides the command `authoring-backend-processgrid`. The checker starts it once, with `uv run --locked --project backend-processgrid authoring-backend-processgrid`, and speaks to it by lines of JSON, one request and one answer at a time:

| Request | Answer |
| --- | --- |
| `{"id": 1, "function": "describe"}` | `{"id": 1, "result": {"engine": "processgrid", "version": "0.1.0a1"}}` |
| `{"id": 2, "function": "validate", "given": G}` | `{"id": 2, "result": {"outcome": …, "diagnostics": […]}}`, for `G` the `given` of a [validation case](../../conformance/README.md#validation) |
| `{"id": 3, "function": "scopes", "given": G}` | `{"id": 3, "result": [{"manifest", "pointer", "variables", "requires", "form"}, …]}`, the places of expressions of the manifests of `G` |
| `{"id": 4, "function": "evaluate", "given": G}` | `{"id": 4, "result": {"outcome": …}}`, for `G` the `given` of an [expression case](../../conformance/README.md#expression), with the output that case format defines |
| `{"id": 5, "function": "admits", "given": {"schema": S, "value": V}}` | `{"id": 5, "result": {"valid": …, "diagnostics": […]}}`: whether the engine admits the value `V` under the self-contained type `S`, with the diagnostics of the values that it does not admit, their pointers into `V` |

The four functions are those of the engine's module `processgrid.checking`, which the backend calls and nothing else: `validate`, `scopes` and `evaluate`, and `admits`, the engine's validation of values against a type, the one it applies to the values of a manifest, with its portable patterns and exact numbers: the checker asks it whether the values of a case fit the types of their scopes and whether a type of the solution accepts or rejects the value of an assertion `accepts` or `rejects`, so that a pattern a solution wrote is matched only by the engine, under the deadline below, and never by the checker itself. The checker gives a package wholly as files (`manifests` empty, every file of the package in `files`, the descriptor included), which a validation case cannot be; the backend passes such a `given` of `validate` or `scopes` to `validate_files` or `scopes_files`. A `given` the case format rejects is answered with `{"id": …, "error": {"kind": "rejected", "message": …}}`, and a line that is not a request with the kind `request`. The backend reads every number that is not an integer as a decimal and writes it back exactly, and so does the checker with this backend: it reads the task, the files of the solution and the engine's answers with such numbers as decimals, compares them as decimals and writes them to the engine as they are written, so that no bound or value is rounded between two requests. The diagnostics of a check result give such a number as a binary float, as JSON is read by default. The checker refuses an engine whose `describe` names another version than the pin, an answer to another request, an answer that is not JSON and a process that ends without answering.

Each request has a deadline: 5 seconds, or the number of seconds the environment variable `AUTHORING_CHECKER_ENGINE_TIMEOUT` gives (a positive number; anything else is refused). The deadline in effect is part of the checker's description of the engine, beside its version and the SHA-256 of its wheel (`timeout`, in seconds), which a run records in its provenance and `authoring-check engine` prints, so that a run resumed or replayed with another deadline shows it. Starting the engine, its `describe` included, has 120 seconds, since uv may first install the engine's environment; an engine that does not start in time is refused. The deadline bounds the whole request, writing it included, so an engine that stops reading its input misses it too. The engine runs in a process group of its own; an engine that misses the deadline of a request — a pattern that takes the engine exponential time, say — is killed with its whole group (uv and the server uv started) and started again for the next request, and what it was asked is judged by [`PGB007`](checker/README.md#codes): validity, when it was asked to validate the package or to give its places of expressions (the package is then judged by that diagnostic alone, and no assertion or behaviour entry runs), or the case, when it was asked to evaluate one. `PGB007` says that the checker could not decide, not that the solution is wrong: the check it concerns is `null` in the result and the result is `undecided` ([the checker](checker/README.md#running-it)), so an answer judged by it has no verdict. In a run the runner records the answer as `undecided`, makes no further call (no correction round is bought for it) and stops the run, which stays incomplete; the answer counts in no number, and a continued run checks it again before it calls any model ([the runner](runner/README.md#undecided-answers)).

### The pin

The engine is pinned by version and by the SHA-256 of its wheel. The requirement `processgrid==<version>` of [`backend-processgrid/pyproject.toml`](backend-processgrid/pyproject.toml) is what the lock is made from; [`backend-processgrid/uv.lock`](backend-processgrid/uv.lock), written by `uv lock`, holds the version and the hash, and is the one place both are read from: by uv, which refuses a wheel with another hash, by `authoring-check engine` and by the runner, which records them. `authoring-check engine` fails when the requirement and the lock name different versions.

Until the engine is published on PyPI, its wheel is taken from the git-ignored directory `backend-processgrid/wheels/`, named in `[tool.uv.sources]` of `pyproject.toml`; the repository holds no wheel and no path outside itself. To use the backend, put the wheel the lock names there (a copy or a symbolic link), then check:

```sh
mkdir -p benchmarks/authoring/backend-processgrid/wheels
cp /path/to/processgrid-0.1.0a1-py3-none-any.whl benchmarks/authoring/backend-processgrid/wheels/
(cd benchmarks/authoring/checker && uv run authoring-check engine)
```

On a machine without the wheel, or without uv, the checks of the backend itself are skipped: `authoring-check engine` says why the engine is not available and exits 1, `scripts/verify.sh benchmarks` skips the backend's own checks with that reason in its summary, and the checker's tests that ask the engine (`checker/tests/test_engine_live.py`) are skipped with the reason and counted as skipped. The replay of a committed run checked with the engine is not skipped: it fails, naming the run as not replayed ([below](#replaying-a-run-checked-with-a-local-wheel)). Nothing else is a reason to skip: a pin that cannot be read, or a wheel whose SHA-256 is not the one the lock pins, is a broken pin, and `authoring-check engine` exits 2 naming the cause, `scripts/verify.sh benchmarks` fails, and the tests that ask the engine fail.

**Moving the pin to a release on PyPI.** In `backend-processgrid/pyproject.toml`, keep the requirement `processgrid==0.1.0a1` (or set the released version), remove the `processgrid` entry of `[tool.uv.sources]`; then run `uv lock` in `backend-processgrid/`, which records the version and the hash of the published wheel, and `uv run authoring-check engine` in `checker/`, which shows them. The current checker then no longer reads `wheels/`, but the replay of every run checked before the move still does: publishing the engine does not by itself restore those replays, and the published wheel restores them only if it is byte for byte the file the run was checked with (below). A run checked with the `processgrid` backend records the engine it used, so a run measured before the move is not continued or re-scored with `--check` after it.

#### Replaying a run checked with a local wheel

A committed run is replayed at its own tree, extracted from git, where `wheels/` is absent. The replay reads the lock of that tree, never the lock of the checkout, and never rewrites it: whatever the current pin says, a run is replayed with the exact wheel it was checked with, identified by its SHA-256, which the run's `provenance.json` records (`checker.engine.sha256`) and the tree's lock pins; a provenance and a lock that disagree are refused. The replay looks for a file with that SHA-256, under any name, in this checkout's `backend-processgrid/wheels/` and in the directory the environment variable `AUTHORING_ENGINE_WHEELS` names ([committed runs](runner/README.md#committed-runs)), and copies it into the extracted tree at the path the tree's lock names. A file of the pinned name with another SHA-256, a build of the same version made again, is refused with both digests named; without any such file the replay fails and says how to stage the file. Either way the run is reported **not replayed**, never as a run whose numbers differ, and the check fails.

To replay a run checked with a local wheel on a clean checkout:

1. Get the exact file: the wheel of the published package `processgrid` of the version the run records, when its SHA-256 is the one the run records (the package index lists the digest of every file it serves), or else the file kept for the run, attached as a release asset of the engine. A wheel built again from the same sources is not the same file unless its SHA-256 says so.
2. Check its digest: `sha256sum processgrid-0.1.0a1-py3-none-any.whl` prints the SHA-256 the run records; for the run of 2026-12-24 that is `e3ec041d23bc17f0846c3e23b4960a9aca3f7dd707d762b8a8efd98bc717de82`.
3. Stage it: put it, under any name, in `backend-processgrid/wheels/`, or in a directory of its own named by `AUTHORING_ENGINE_WHEELS`, then run `authoring-run committed --results ../results --bench ..` from `runner/` or `scripts/verify.sh benchmarks`.

Keep the wheel of every engine a committed run was checked with in one of these places for as long as the run is committed.

**In the repository's hosted CI.** The job `benchmarks` of [`ci.yml`](../../.github/workflows/ci.yml) has no engine wheel: it stages none, the engine is not yet published, and the job is given no directory in `AUTHORING_ENGINE_WHEELS`. It runs `scripts/verify.sh benchmarks` as everywhere else, so it skips the backend's own checks with the reason (`authoring-check engine` exits 1), and it **fails** the replay of every committed run checked with the `processgrid` backend — today the run of 2026-12-24, which is also the baseline. The verdict line of the committed runs, which the summary of the check repeats, names each such run as `not replayed`, with the reason, and the baseline as `not re-scored`; it never counts them among the runs replayed. A replay is the evidence that a committed run's numbers stand, so it is not skipped for want of a file: the job stays red until the wheel is staged for it, by a step that fetches the exact file into a directory named by `AUTHORING_ENGINE_WHEELS` and checks its digest as above.

### Eligibility of the engine

`authoring-check task-set --language cel --backend processgrid` judges every reference solution, accepted alternative and wrong solution of the task set with the engine: a reference solution and an alternative must solve their task, and a wrong solution must be rejected by the check its `expect.yaml` names, with the code and the pointer it names, by a diagnostic naming the misspelt field for the paired control, and, when that check fails the reference solution too, with a diagnostic the reference does not have. A member the checker could not decide (`PGB007`, an engine that missed its deadline) is a disagreement whatever its `expect.yaml` names, printed as `UNDECIDED` and counted apart in the summary (`undecided`): a check that was not decided proves no rejection. It prints the counts and every disagreement and exits 1 when there is one. It judges a [revision](#revisions-of-the-task-set) of the task set, by default the latest (`--revision N`). The reference checker agrees with both revisions (33 of 33 reference solutions, 8 of 8 alternatives, 105 of 105 wrong solutions, 22 of 22 pairs). With the engine 0.1.0a1, built from its sources before its publication:

| | Judged | Agree, revision 1 | Agree, revision 2 |
| --- | --- | --- | --- |
| Reference solutions | 33 | 25 | 33 |
| Accepted alternatives | 8 | 7 | 8 |
| Wrong solutions | 105 | 102 | 105 |
| Paired controls | 22 | 22 | 22 |

The engine passes every paired control and lets no wrong solution pass. On revision 1 it disagrees twelve times, and each disagreement is a defect of a task, which the reference checker does not see because it does not implement the rules involved:

- `change-add-drift-gate`, `create-peak-evaluation-suite`, `create-release-policy` (with its alternative `unreleased-by-default`) and `repair-policy-gates`: the dataset `evals/spectra.jsonl` of the start files gives expected outputs without the `explanation` that the output type of the agent `spectrum-reader` requires ([`PGV110`](../../docs/validation.md#pgv110)).
- `change-promote-canary` and `repair-environment-effects`: the environment names a process or a connection that the package does not hold ([`PGV015`](../../docs/validation.md#pgv015)).
- `create-instrument-alarm-trigger` (the reference solution and the wrong solutions `acknowledgement-ignored` and `code-contains-prefix`) and `change-add-urgent-request-filter` (the reference solution and `stat-forgotten`): the behaviour cases of an event trigger give no `publishedAt`, which the [context of an event](../../docs/manifests/trigger.md) always has, so the engine finds the cases outside the types of their scope (`PGB005`) and runs none. In `change-add-urgent-request-filter` the engine also rejects the edge of the trigger's `input` into the process's input (`PGV021`): `has(trigger.payload.priority) ? trigger.payload.priority : 'routine'` has the type `string`, the common type of a string enumeration and a string literal ([Operators and calls](../../profiles/expression-cel.md#operators-and-calls)), and the process requires the enumeration. The task was written for the reference checker, which does not check that edge; no expression with a literal default can give the enumeration.

Revision 2 repairs these eight tasks ([Revision 2](#revision-2)), and the engine agrees with all of it. `checker/tests/test_engine_live.py` holds the disagreements of each revision, the twelve of revision 1 and none of revision 2: it fails when the engine disagrees anywhere else.

### Comparison with the reference checker on recorded answers

`authoring-run compare --results R --bench .. --backend processgrid --output FILE`, run from `runner/`, checks every recorded answer of a run's cells in the languages of the backend again with that backend, scores the cells as `rescore` does, and writes the verdicts beside those the run recorded; it changes nothing in the run. A verdict on a recorded conversation is not what a run with the engine would have measured, because the correction rounds depend on the diagnostics the model was shown. The comparison of the run of 2026-12-01 is [`results/2026-12-01/backend-processgrid.json`](results/2026-12-01/backend-processgrid.json), with the cause of every difference in [`backend-processgrid.md`](results/2026-12-01/backend-processgrid.md) beside it.

## The language guides and their fairness

The guides are the only text that differs between arms, so they decide what a model knows about its language. They were kept fair in these ways:

- **The same structure.** Each guide has the same sections in the same order — where expressions go, scopes, literals and operators, conditions, absent and null fields, lists, strings, numbers and money, timestamps and durations, building objects, unions, what the language cannot do, common traps, idioms — and ends with an idioms table whose rows are the same needs in the same order, each answered in the language or marked not expressible. A test checks that the sections are the same.
- **Comparable length.** A test checks that no guide is more than 20% longer than another, in words; they are within 10% of each other.
- **The traps of each language are told.** Each guide names the mistakes an author of that language makes most: in CEL the habits of JavaScript and the presence test `has()`; in JSONata the single item that is not a list, the empty sum, the comparisons with an absent field and truthiness; in JMESPath the backtick literals, operands returned by `&&` and `||`, `!` binding tighter than `.`, and the filter that sees only the item. Each guide warns about the traps of its own language at the same level of detail, so that no arm is warned while another is not.
- **The limits of each language are told** in the same section, honestly: what cannot be written, rather than workarounds that would not pass.
- **The CEL guide follows the profile exactly**: its operators, the six adopted extension functions (`lowerAscii`, `upperAscii`, `slice`, `distinct`, `math.greatest`, `math.least`), the removed features and what the profile cannot express. The JSONata and JMESPath guides follow the libraries the spike measured, `jsonata-python` 0.7.2 and `jmespath` 1.1.0, which implement the reference definitions of those languages.
- **No task's answer is in a guide.** The examples use the same laboratory, but the idioms are generic, and each guide's example for a need is the counterpart of the others'.

## Adding a task

A task is added, or a task that a committed run measured is changed, in a new [revision](#revisions-of-the-task-set): its whole directory goes under `revisions/<n>/<family>/<task-id>/`.

1. Choose the family and an identifier in kebab-case, and create `tasks/<family>/<id>/`.
2. Write `prompt.md` without the syntax of any expression language; fix the names a check relies on — files, step identifiers, the order of cases — in the prompt.
3. Put the starting package under `start/`, with its descriptor `processgrid.yaml`; a repair task's start files are invalid, with only plain paths as expressions, and its prompt quotes their diagnostics.
4. Write `task.yaml`: the outputs, assertions that every right solution passes, and for a task with expressions a behaviour entry for each expression that matters, with cases that reach every boundary of the declared domain.
5. Write the reference solution for every language that can express the task, and declare the others `inexpressible`.
6. Write at least one plausible wrong solution with its `expect.yaml`, and, when the reference solution holds any expression, the paired control `misspelt-field` in every language of the task, with a behaviour entry on the string it misspells.
7. Run `uv run --project tools pgspec fmt` and the tests below.

## Testing the task set

The tests in [`tests/`](tests/) need no checker:

```sh
uv run --project tools pytest benchmarks/authoring/tests
```

They validate every `task.yaml` and `expect.yaml` (of wrong solutions and of alternatives) against their schemas and show that the task schema rejects malformed tasks; check that each task is complete and that every arm has the same prompt; validate every reference solution against the schemas of the specification with `pgspec validate`; check that the diagnostics of every repair prompt are valid diagnostics with registered codes and pointers into the start files, and that their schema diagnostics are exactly those `pgspec validate` reports; check that the guides have the same sections and comparable lengths; and run [`tests/reference_check.py`](tests/reference_check.py) in the environment of the [expression spike](../../spikes/expressions/README.md). That script evaluates every behaviour case of every reference solution with the spike's CEL prototype and its JSONata and JMESPath adapters, checks that every wrong solution fails the check its `expect.yaml` names, and that every paired control differs from its reference in one field name only. The CEL prototype predates the adopted extension functions, so the script evaluates a whole value `math.greatest(list)` or `math.least(list)` by evaluating the list with the prototype. It also reports the paired controls that the spike's names-only checks do not detect, which are names read through `$$` in JSONata. The assertions `accepts`, `rejects`, `cron` and `reference`, and a wrong solution whose `expect.yaml` names a code of a static rule beyond expressions, are beyond the spike's prototypes; the script counts them as decided by the reference checker, whose test [`tests/test_task_set.py`](checker/tests/test_task_set.py) checks every reference solution, every alternative and every wrong solution of the task set with the checker that scores the benchmark.

## Results

[`results/`](results/) holds what the checkers and the runner produced and the repository keeps:

- `results/eligibility/`: the expression jobs of the task set and the tables of the Python and TypeScript checkers, with a cell for every task and language: those of revision 1 at its top, those of each later revision `n` in `revision-<n>/` ([Eligibility of a checker](#eligibility-of-a-checker)). Verification regenerates them for every revision and fails on a difference.
- `results/runs.json`: the index of the committed runs. It lists every run, names the current baseline or none (`null`), and names every other directory of `results/` that is not a run, with the reason. Verification fails when the index and the directories disagree, when a listed run lacks a file it must hold, or when the index lists no run.
- `results/<run-name>/`: a measured run of models against the task set, with its configuration, every call recorded, the numbers in `scores.json`, a `REPORT.md` and `provenance.json`, the git tree of the repository that measured it and, for a run measured since the runner records it, the backend of the checker. A run may also hold informative files added after it, such as the comparison with another backend; they change none of its numbers. Verification replays each run at that tree and fails unless the numbers are reproduced exactly; the baseline must also reproduce them with the current checker.

When a committed run must be measured again, and how, is in [the runner's README](runner/README.md#committed-runs).

