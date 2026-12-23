# Reference checker

The checker that scores the authoring benchmark: given a task and the files a model returned, it decides whether the task is solved and returns the diagnostics a model is shown in a correction round. It checks every expression language the benchmark compares: the restricted CEL profile ([`profiles/expression-cel.md`](../../../profiles/expression-cel.md)), JSONata and JMESPath.

It is benchmark tooling, not an engine. It implements a part of [static validation](../../../docs/validation.md), enough to judge the tasks, and nothing it reports defines what an engine must do. This directory is not normative.

## Running it

It needs Python 3.12 and [uv](https://docs.astral.sh/uv/), and a checkout of this repository: schema validity is decided by `pgspec validate` of [`tools/`](../../../tools/README.md#validating-documents), and assignability by the prototype in [`spikes/schema-profile/`](../../../spikes/schema-profile/README.md), each run by uv in its own locked environment.

```sh
cd benchmarks/authoring/checker
uv sync --locked
uv run authoring-check TASK-DIR --language cel                      # the reference solution
uv run authoring-check TASK-DIR --language jsonata --solution DIR   # any solution
uv run authoring-check expressions [--tasks DIR] --out jobs.json    # the expression jobs
uv run authoring-check eligibility [--tasks DIR] [--jobs jobs.json] --out table.json
uv run authoring-check conformance [--check]
```

The checker finds the repository above the task directory, the current directory or its own files; `AUTHORING_CHECKER_SPEC_ROOT` names it explicitly. The tasks default to `benchmarks/authoring/tasks/`.

The first form prints the result as JSON (`solved`, `undecided`, `checks`, `diagnostics`) and exits 0 when the task is solved, 1 when it is not and 2 on a usage error. Each of the three `checks` is `true` when it passed, `false` when it failed, and `null` when the checker could not decide it ([`PGB007`](#codes)) and nothing that failed decided it anyway; `undecided` is `true` when a check is `null`. An undecided result proves neither that the task is solved nor that it is not: `solved` is then `false`, but a run must not score it as a failure of the model. A result recorded before `undecided` existed has no `null` check and reads as decided. From Python:

```python
from authoring_checker import CheckResult, check_solution

result: CheckResult = check_solution(task_dir, "cel", {"processes/route-sample.yaml": text})
result.solved, result.undecided, result.checks["validity"], result.diagnostics
```

`files` maps package-relative paths to text. Only the files of the task's `outputs` are taken from it, and the start files of the task are added for every other path. A file that is not one of the `outputs` is ignored: the preamble asks for the files the task names and nothing else, and the task is checked on exactly its `outputs` with the start files ([the task format](../README.md)), so an extra file can neither replace a start file nor fail an answer. An output that `files` does not give is missing (`PGB001`) even when a start file has its path: that start file stays in the package so that the other files are checked as usual, but nothing is reported about it and no assertion or behaviour entry is run on it.

## What is checked

A solution solves a task when all three checks pass.

**Validity.** Every `.yaml` and `.yml` file of the package is read and validated against the schema of its kind by `pgspec validate`. A file that cannot be read is reported with `PGV001`, `PGV002` or `PGV003`, with the line in the message; a schema violation with its `PGS` code. A manifest that violates its schema takes part in no further rule, and references to its name are not reported. On the other manifests these static rules are applied:

| Rule | What |
| --- | --- |
| `PGV013`, `PGV014`, `PGV015`, `PGV016` | the `uses` of `skill`, `agent` and `subprocess` steps and of the elements of a composite skill resolve, among the manifests of the package, to a manifest of the kind the position requires with a version in the range; the highest such version is used |
| `PGV029`–`PGV032` | step identifiers are unique; `start`, `next`, `default`, case `next` and `onError` name a step of the same graph; every step is reachable |
| `PGV025`, `PGV026` | a step is read only where it is certain to have completed, and its failure only where every path arrives through its `onError` |
| the codes of the area `X` | every `${ … }` of a process and of a skill is checked in the scope [scope introspection](../../../docs/validation.md#scope-introspection) gives it |
| `PGV021` | the edges of a process and of a skill: the `with` of a `skill`, `agent` or `subprocess` step into the input type of what its `uses` resolves to (at the `with`, or the step when it has none); the `output` of an `end` step of the process's graph into its output type; a value of `assign` into its field of the state type; `initialState` into the state type; the `with` of an element of a composite skill into the input type of the skill it calls, and its `result` into the output type of the skill; and, of an agent, the input or output type it checks into the input type of each guardrail, and the guardrail's output type into the verdict type |
| `PGV023` | the whole-value expression of a branch `when`, a map `items`, a wait `condition` or `timestamp`, an assignee, a trigger's `filter` and the `condition` of a `condition` trigger has the type its position requires, and that of the `title` and the `instructions` of a human step and of the `message` of a failure a type that a template can embed; for JSONata and JMESPath on the type inferred from the syntax tree, or else on the value it gives in every behaviour case |

A task's required output that is missing is `PGB001`. The other edges of `PGV021` — the `answer` of a human step's timeout, the `payload` of a failure, the input and the `source` of a trigger, the metrics of a suite — and the other rules of the catalogue are not implemented.

**Edges.** The source of an edge of a value is the [type of the value](../../../docs/validation.md#the-type-of-a-value), computed from the value without evaluating it: a closed record for an object, whose member is not required when it is a whole-value plain path to a field that may be absent; a tuple for an array; `{"const": v}` for a literal; `{"type": "string"}` for a template; the schema of the location a plain path reads; and the type of any other expression — for CEL the [schema of the expression](../../../profiles/expression-cel.md#the-schema-of-an-expression): the type its checker gives, except that a list produced by `filter` keeps the schema of the items of its receiver, a list produced by `map` the `minItems` and `maxItems` of its receiver, and a count is `{"type": "integer", "minimum": 0}` (`src/authoring_checker/bounds.py`); for JSONata and JMESPath the type inferred from the syntax tree where that is a type of its own: a boolean, a string or null; an integer for an integer literal; `{"type": "integer", "minimum": 0}` for a count (`$count`, `$length`, `length`), as for CEL's `size`; a number for another numeric literal. A count is therefore assignable to an integer with `minimum: 0` in all three languages, and not to one with a greater `minimum` or with a `maximum`; a CEL arithmetic result carries no bounds, so `size(x) - 1` is not assignable to an integer with a `minimum`. An expression whose type is not known (one that failed its check, or one whose type is not inferred) takes no part, as the rules of application require: in its place the source has the schema the target has at the same place, so that the rest of the value is still compared; where the target has no single schema there (a union, a reference), the edge is not checked. So the edge of a literal of the wrong type is reported the same in every language. Whether the source is assignable to the target is decided by the prototype of [assignability](../../../profiles/assignability.md), `spikes/schema-profile/assignable.py`, run in its own environment as `pgspec validate` is (`src/authoring_checker/assignability.py`): the pairs of one check are sent to it at once, and a pair decided once is not sent again. The checker does not implement the algorithm itself, so that its verdicts are the prototype's; the message carries the prototype's pointers into the value and the type, and its reason. A type is made self-contained before it is compared, except a type of an agent or a guardrail that refers to no file, which is compared as written so that its recursive references keep their meaning (`src/authoring_checker/edges.py`).

**Scope derivation.** The scope of an expression of a process holds `input`, `state` when the process has a state type, `steps` with the steps certain to have ended (by the facts of [scope introspection](../../../docs/validation.md#the-facts-at-a-step)) and the item of every enclosing `map`. The output type of a `skill` or `agent` step is the output type of the manifest its `uses` resolves to; of a `subprocess` the output of the process, or `runId` when detached; of a `map` a list of the result type of its body, from the types of the values of its `end` steps; of a `parallel` the record or union of the result types of its branches; of a `wait` the signal's payload type; of a `human` step its form. `initialState` sees `input` only; a failure in an `onError` also sees the step's own error. An element of a composite skill sees `input` and the elements before it, its `result` every element; a prompt or code skill sees `input`. A type written as a reference, `{"$ref": "types/x.schema.json#/$defs/y"}`, is resolved in the files of the package, relative to the manifest. Where a type cannot be resolved — an unresolved reference, an expression that failed to check — the expressions that read it are only parsed, so that one mistake is reported once. The scopes of the expressions of the other kinds (triggers, agents, suites) are not derived here: they are taken from the `types` of the task's behaviour entries on the same file, merged, and an expression for which no entry gives types is only parsed. What a trigger declares replaces the given types: the `payload` of the context of an `event` or a `webhook` trigger has the payload type the trigger declares (any value when it declares none), and the `value` of a `condition` trigger the output type of its source skill.

**Languages.** CEL is checked by the full type checker of the prototype, extended with the six functions of the extension libraries the profile adopts — `lowerAscii`, `upperAscii`, `slice`, `distinct`, `math.greatest`, `math.least` — which the prototype predates (`src/authoring_checker/celext.py`). JSONata and JMESPath have no type checker: their expressions are checked by a names-only check that walks the syntax tree of their library, follows each path whose context the scope's schemas give, and reports a field name the schema does not have as `PGX202`; it does not see through variables other than `$` and `$$`, lambdas or functions, and reports no type errors. For the type a position requires (`PGV023`), the type of a JSONata or JMESPath expression is inferred from its syntax tree where that can be done statically: literals, comparisons, boolean operators, string concatenation and arithmetic, array and object constructors, the functions whose result has one type, and plain paths, whose schema the scope gives (`src/authoring_checker/inference.py`). An expression whose type is not inferred is checked where it is evaluated: a behaviour case on which it gives a value of another type is `PGV023`, with the value in the message. So an expression that CEL rejects for its type is rejected in the other two languages too, statically when its type can be told and otherwise on the cases. For JSONata the checker extends the adapter's walk so that a path that begins with `$$`, the root, is followed from the scopes (`src/authoring_checker/jsonataext.py`). JSONata's tree carries positions, so a name is located exactly; JMESPath's tree has none, so a name is located by searching the expression's text for it from the end of the previous name. In all three languages the scopes are variables of the expression: for JSONata and JMESPath they are members of the document the expression is evaluated against, so that `input.sampleId` and `steps.weigh.output.grams` read the same in every language, and a map's item is read by the name in its `as`. A template converts the value of each embedded expression as the CEL profile does: a string as it is, a number in the shortest form that reads back the same, `true` and `false`; any other value is an evaluation error.

**Assertions.** Each assertion reads a file of the result as JSON data. `exists` and `absent` test the pointer; `equals` compares with JSON equality; `contains` holds when an array has an equal item or a string contains the string; `matches` searches a string with a pattern of the portable subset of regular expressions; `count` compares the number of items or members. `accepts` and `rejects` make the type at the pointer self-contained, its references resolved in the package, and validate the value against it with the validator of the type profile in `src/authoring_checker/instances.py` (exact decimal bounds, lengths in code points, patterns of the portable subset, the formats of the profile), or, with the `processgrid` backend, with the engine's validation, every number read exactly ([the processgrid backend](../README.md#the-processgrid-backend)); `cron` compares the minutes, hours and (month, day, weekday) days two cron expressions fire on, a day field and a weekday field other than `*` being both restricted; `reference` compares the name and the released versions two ranges admit (`src/authoring_checker/assertions.py`). A failed assertion is `PGB002`, with the task's `because`.

**Behaviour.** Each entry names a string that holds an expression. Every case is evaluated with the scopes it gives, checked against the derived scope — the `types` of the entry stand in only for a scope that is not derived, and never replace a type the package declares — with `steps` narrowed to the steps the case gives, and a case's `item` given the name of the map's item. Before any case is run, the values of every case are validated against the types of their scopes (of `steps`, the steps the scope has): a value the package's types do not admit is `PGB005`, located at the expression, naming the place in the value and the reason, and no case of the entry is run. The values of a task are fixed, so a contract of the model's that contradicts them cannot earn credit through expressions evaluated on them. The validation applies the keywords of the type profile, with numbers compared exactly and patterns read as portable regular expressions, and asserts the formats of the profile (`src/authoring_checker/instances.py`). A whole-value plain path that is the value of a member may read an optional field without a test; it is evaluated by following the path, and is absent when a field on it is. A wrong value is `PGB003`, an unexpected error or a missing one `PGB004`; the diagnostic shows the scope and the value found but not the value required, so that a correction round tells the model that its expression is wrong for an input without handing it the answer. An entry that cannot be run (no expression at the location, no scope) is `PGB005`; a language that the task declares inexpressible is `PGB006`.

Every diagnostic is in the format of [`diagnostic.schema.json`](../../../schemas/common/diagnostic.schema.json), with the file in `source` and the location in `pointer`, and a `span` inside the string for a mistake in an expression.

## Codes

The outcomes of the benchmark's own checks are reported with the codes of the area `B`, registered in [`diagnostic-codes.json`](../../../schemas/common/diagnostic-codes.json) as reported by the benchmark. They are not codes of the specification, and an engine never reports them.

| Code | Severity | Reported when |
| --- | --- | --- |
| `PGB001` | error | A file of the task's `outputs` is not in the solution. |
| `PGB002` | error | A structural assertion does not hold; the message carries its `because`. |
| `PGB003` | error | An expression gives, for the scope of a case, another value than the task requires. |
| `PGB004` | error | An expression ends in an error where the case requires a value, or gives a value where it requires an error. |
| `PGB005` | error | A behaviour entry cannot be run: its location holds no expression, its scope is not known and the task gives no types, a case does not give a value the expression reads, or the values of a case do not have the types the package declares for their scopes. |
| `PGB006` | error | The task declares the language of the run inexpressible; the task counts as not solved. |
| `PGB007` | error | The checker could not decide: the engine of the `processgrid` backend did not answer within its deadline ([the processgrid backend](../README.md#the-processgrid-backend)). It is a failure of the checker, not a mistake of the solution; the result is undecided, and a run suspends the answer instead of scoring it ([undecided answers](../runner/README.md#undecided-answers)). |

## Expression jobs and eligibility

`authoring-check expressions` writes, for every task whose reference solution holds an expression, every language it does not declare inexpressible and both members of its paired control — the reference solution and `wrong/misspelt-field/<language>/` — every embedded expression of the output files as a job, in the format of [`expression-jobs.schema.json`](expression-jobs.schema.json):

```json
{
  "task": "flag-acidic-vial",
  "language": "jsonata",
  "solution": "misspelt-field",
  "file": "processes/check-vial.yaml",
  "pointer": "/spec/steps/done/output/acidic",
  "form": "whole",
  "value": "${ steps.measure.output.hp < 7 }",
  "text": " steps.measure.output.hp < 7 ",
  "offset": 2,
  "absentAllowed": true,
  "scope": {"input": {"type": "object", "...": "..."}, "steps": {"...": "..."}},
  "expectMisspelt": "hp"
}
```

`value` is the whole manifest string, verbatim; `text` is the source between `${` and its `}`, verbatim, at code point `offset` of `value`. `scope` maps each variable to a self-contained schema of the type profile, with every reference resolved; it is `null` where the scope is not derived or reads a type that is not known, and the expression is then only parsed. `absentAllowed` marks a whole value that is the value of a member, where a plain path may read an optional field without a test. The scopes are derived once, here, so that a checker of another ecosystem judges the same expressions in the same scopes and derives nothing itself.

A checker judges a job without evaluating anything: it checks `${` + `text` + `}` as a whole value in `scope` (or parses it when `scope` is `null`). `authoring-check eligibility` enumerates its cells from the task set itself — every task directory below `--tasks`, in every language — never from the jobs, so that a task cannot drop out of the table by having no jobs. Each cell is one category: `pair`, judged from the jobs; `inexpressible`, the task declares the language inexpressible; `no-expression`, no output file of the reference solution holds a `${`; or `missing`, the reference holds an expression but the task has no control `wrong/misspelt-field/<language>/` with its `field`. A language passes a pair when no job of the reference solution has a diagnostic and a job of the wrong solution has a diagnostic that names `expectMisspelt` in its `actual` or its message and, when it has a span, covers the field. The table gives, per task and language, the category and the outcome with the diagnostics of both members, and per language the number of cells of each category and of pairs passed; `allPassed` holds when there is a pair, every pair passed and no cell is missing. The command exits 1 when a pair failed or a cell is missing. How the categories count towards eligibility is set out in [the benchmark's README](../README.md#eligibility-of-a-checker).

A checker of another ecosystem enumerates the same cells from the task directories and needs, to fill its pairs from the same file: a reader of the jobs; per language a parser and a checker of an expression against the scope schemas — for CEL a type checker of the profile, for JSONata and JMESPath a names-only walk of the library's syntax tree; and the rule above for naming the field.

## Conformance

`authoring-check conformance` runs the validation cases of [`conformance/cases/validation/`](../../../conformance/cases/validation) that the checker can decide, with CEL, and writes [`conformance/results/reference-checker.json`](../../../conformance/results/reference-checker.json) in the [result format](../../../conformance/result.schema.json), every other case as `skip`, and [`reference-checker.details.json`](../../../conformance/results/reference-checker.details.json) beside it with the expected and the actual code, pointer and source of every executed case, and the cases not executed: by each rule they cite that the checker does not implement, or by the reason. A case is executed when it gives only manifests and either cites no rule outside the area `S` — then only when every manifest violates its schema, as the repository's own checker decides — or cites only rules of the table above and gives only processes, skills and agents. The assignability pairs of the suite are cases of this kind, each on the edge of an agent's guardrail, so all of them are executed. An expected diagnostic that states `expected` matches only a reported one with an equal `expected`, which only the schema diagnostics of `pgspec validate` carry. With `--check` it compares the files with those of the repository; a case whose expectation is not met, a wrong expected code or `expected` member among them, fails the run. The result is not a claim of conformance.

## How the expression prototypes are reused

The checker uses the prototypes of the [expression spike](../../../spikes/expressions/README.md) — the CEL parser, type checker and evaluator, the `${ … }` embedding, the diagnostics and the adapters of JSONata and JMESPath — as a promoted copy in `src/authoring_checker/expressions/`, identical to the spike except that its imports read `authoring_checker.expressions.`. A copy, not an import of the spike's directory, so that the checker can be installed into the environment of another project, such as the runner, without the layout of the repository. `tests/test_promoted.py` fails when a module differs from the spike or a pinned library differs from the spike's pin; `uv run python -m authoring_checker.promote` copies them again. What the checker adds to the prototypes — the six extension functions of CEL and the root paths of JSONata — lives outside the copy, in subclasses of its checker, evaluator and walker that the checker puts in place, so that the copy stays the spike's code. The copy is linted and tested where it comes from, so this project's ruff and coverage leave it out; its types are checked here too.

## Development

```sh
uv run ruff check . && uv run ruff format --check .
uv run pyright && uv run mypy
uv run pytest                       # with a coverage floor of 90 %
uv run authoring-check conformance --check
```

`scripts/verify.sh benchmarks` runs all of these. `tests/test_task_set.py` checks the task set of the benchmark itself: every reference solution and accepted alternative solves its task, and every wrong solution fails the check its `expect.yaml` names, with its `code` when it names one. The other tests use the small tasks under [`tests/tasks/`](tests/tasks) — a `create`, a `change` and a `repair` task, each with a reference solution in every language, a wrong solution with a misspelt field and one other wrong solution — written to the task format of the benchmark.
