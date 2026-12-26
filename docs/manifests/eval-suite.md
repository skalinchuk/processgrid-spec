# EvalSuite

An `EvalSuite` manifest describes an evaluation of an agent or a process: a dataset of cases, the metrics that score each case, the thresholds the scores must reach, budgets of latency and cost, and a baseline the target must not fall behind. The [evaluation gate](policy.md#the-gates) of a policy runs suites, and their results decide whether a version may be promoted. The schema is [`eval-suite.schema.json`](../../schemas/eval-suite.schema.json); a record of a dataset has the schema [`evals/record.schema.json`](../../schemas/evals/record.schema.json), the input of a metric [`evals/metric-input.schema.json`](../../schemas/evals/metric-input.schema.json) with the observation of a case [`evals/observation.schema.json`](../../schemas/evals/observation.schema.json), the score record of a run [`evals/score-record.schema.json`](../../schemas/evals/score-record.schema.json), and a latency budget [`common/latency-budget.schema.json`](../../schemas/common/latency-budget.schema.json).

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. It builds on the [shared definitions](common.md) and on [Versions of manifests](../versioning.md). The examples come from the laboratory of the other chapters; complete suites are in [`examples/valid/eval-suite/`](../../examples/valid/eval-suite/).

## Contents

- [The manifest](#the-manifest)
- [Target](#target)
- [Dataset](#dataset)
- [Metrics](#metrics)
- [Judge](#judge)
- [Budgets](#budgets)
- [Baseline](#baseline)
- [The result of a suite](#the-result-of-a-suite)
- [Static rules](#static-rules)

## The manifest

`EvalSuite` is not a versioned kind: its `metadata` is [`metadata.schema.json`](../../schemas/common/metadata.schema.json), and a suite is identified by its name. Because every manifest has a [digest](../versioning.md#the-digest-rule), a result records the digest of the suite it was obtained with, and the digest covers the dataset, which is a file the suite refers to.

```yaml
apiVersion: processgrid/v1alpha1
kind: EvalSuite
metadata:
  name: classification-accuracy
spec:
  target:
    kind: agent
    uses: sample-classifier@^2
  dataset:
    file: evals/classification.jsonl
  judge:
    connection: judge-model
  metrics:
    label-match:
      class: deterministic
      uses: match-label@^1
      threshold: 0.9
    reasoning-sound:
      class: model-judged
      uses: judge-reasoning@^1.2
      aggregate: median
      threshold: 0.75
  budgets:
    latency:
      p50: 2s
      p95: 8s
    costPerCase:
      amount: 3
      currency: EUR
  baseline:
    channel: stable
    maxRegression: 0.02
```

| Member of `spec` | Required | Meaning |
| --- | --- | --- |
| `target` | yes | The agent or process evaluated. |
| `dataset` | yes | The file of cases. |
| `judge` | with a model-judged metric | The connection model-judged metrics call their model through. |
| `metrics` | yes | The metrics, each with a threshold. |
| `budgets` | no | Limits on latency and cost. |
| `baseline` | no | The version the target is compared with. |

## Target

`target` names what the suite evaluates: `kind` is `agent` or `process`, and `uses` is a [reference](common.md#references-to-manifests) `name@range`. The range says which versions the suite can evaluate. When a gate runs the suite, the version evaluated is the candidate the gate runs for; it MUST satisfy the range. When the suite is run on its own, the version is the one the reference resolves to.

## Dataset

`dataset` is a [file reference](common.md#file-references) to the dataset, a file of the package in **JSON Lines**: UTF-8 text in which every line holds one JSON object, the record of one case, and ends with a line feed. A dataset has at least one record, and its records are its cases in the order of the file. A line MUST NOT be empty, and a record MUST NOT span lines.

A record has the schema [`evals/record.schema.json`](../../schemas/evals/record.schema.json):

| Member | Required | Meaning |
| --- | --- | --- |
| `id` | yes | The identifier of the case, unique in the dataset: letters, digits, `.`, `_` and `-`, beginning with a letter or a digit. |
| `input` | yes | The input the target is run with, of the input type of the target. |
| `expected` | no | The output the target is expected to produce, of the output type of the target. |
| `metadata` | no | Further data about the case for the metrics to read: an object whose members are lower camelCase names and whose values are any JSON values, such as the steps a process is expected to take or the tools an agent is expected to call. |

```json
{"id": "spectrum-13", "input": {"sampleId": "S-000413", "spectrum": [0.12, 0.31, 0.08]}, "expected": {"label": "organic"}, "metadata": {"expectedTools": ["lookup-reference-spectra"]}}
```

The record is the whole of a case: a metric learns what a case expects from `expected` and `metadata` and from nothing else.

## Metrics

`metrics` maps the name of each metric, a kebab-case name chosen by the author, to the metric. A metric scores one case at a time; the scores of all cases are then aggregated into the score of the metric, which must reach the metric's `threshold`.

| Member | Required | Meaning |
| --- | --- | --- |
| `class` | yes | `deterministic` or `model-judged`. |
| `uses` | yes | The skill that scores a case, as `name@range`. |
| `aggregate` | no | `mean` (the default), `median` or `min`. |
| `threshold` | yes | The score the aggregate must reach, from 0 to 1. |

The specification defines how a metric is called and what it returns; it defines no metric of its own. A metric is a skill, so that metrics are written, versioned, shared and pinned like every other skill.

### The two classes

- A **deterministic** metric computes its score from the case and the observation alone: for the same case and observation it returns the same score. Exact or fuzzy comparison of the output with `expected`, validity of the output against a schema, the tools called compared with those expected, the path a process took, and limits on latency, tokens or cost are deterministic metrics. Its skill MUST declare no effect.
- A **model-judged** metric asks a model for the score. Its skill is a **judge**: a skill whose implementation is a prompt, with a typed input and a typed score output as below. It declares the effect `model.invoke` and no effect that changes anything outside the engine. Its score is only as reliable as the judge, which is why it runs through the suite's [judge connection](#judge).

### The metric contract

The skill of a metric is invoked once for each case, after the target has run for that case. It receives a value of the schema [`evals/metric-input.schema.json`](../../schemas/evals/metric-input.schema.json), an object with these members:

| Member | Value |
| --- | --- |
| `case` | The record of the case, as it is in the dataset: a value of the [record schema](../../schemas/evals/record.schema.json). |
| `observation` | What happened when the target ran for the case; see below. |

The **observation** is an object with these members; its schema is [`evals/observation.schema.json`](../../schemas/evals/observation.schema.json):

| Member | Value |
| --- | --- |
| `output` | The output of the run, when it completed. |
| `error` | The typed failure of the run, when it failed: an object with `type`, `message` and `payload`. Exactly one of `output` and `error` is present. |
| `path` | For a process, the identifiers of the steps that completed or failed, in the order in which they did; for an agent, the empty list. |
| `toolCalls` | The calls of skills that agents made during the run, in order: for each, `skill`, the name of the skill, `version`, its version, `input`, and `output` or `error`. |
| `latency` | The time from the start of the run to its end, in milliseconds, an integer. |
| `tokens` | The tokens of every model call of the run, as an object with the integers `input` and `output`; zero when there was none. |
| `cost` | The cost of the run as the engine accounts for it, an amount of [money](#money). |

**The input type.** The **input of a metric for a target** is the type that the schema of the input of a metric becomes when the types of the target are put in their places; everything else in it stays as it is:

| At | The type |
| --- | --- |
| `case.input` | The input type of the target; for an agent without `input`, the closed, empty object. |
| `case.expected` | The output type of the target; the member stays optional. |
| `observation.output` | The output type of the target; the member stays optional, because a run can fail. |

This type MUST be [assignable](../../profiles/assignability.md) to the input type of the metric's skill ([PGV021](../validation.md#pgv021)). The values that a metric receives have it: the `input` and the `expected` of every record have the types of the target ([PGV110](../validation.md#pgv110)), and so has the output of a run that completed. A skill can therefore declare the types it reads, and a judge read them in its expressions, where a skill with the input type `{}` accepts the case of every target and can read nothing of it. When the `target` does not resolve, or a type of it cannot be used, the input of the metric is not checked ([How the rules are applied](../validation.md#how-the-rules-are-applied)).

The output type of the skill MUST be a record with the member `score`, a number from 0 to 1, where 1 is the best; it MAY have further members, such as an explanation, which are recorded and not interpreted. A score outside 0 to 1 is a failure of the metric, and a metric whose skill fails for a case gives that case the score 0, with the failure kept in the score record ([H-EVAL-4](../../semantics/host/evaluation.md#metrics)); a judge's answer is read as it is, without repair ([H-EVAL-5](../../semantics/host/evaluation.md#metrics)).

A failed run is a case like any other: the metric receives the failure in `observation.error` and decides its score.

### Aggregation

The scores of the cases are aggregated into the score of the metric by `mean`, `median` or `min` ([H-EVAL-7](../../semantics/host/evaluation.md#scores)). Aggregation is exact, and a score exactly at the threshold passes ([H-EVAL-6, H-EVAL-8](../../semantics/host/evaluation.md#scores)).

## Judge

`judge.connection` is the local name of a connection, bound in the [environment](environment.md#connections) the suite runs in, through which every model-judged metric of the suite calls its model, in place of the connection its skill names. A suite with a model-judged metric MUST have a `judge`. Naming the judge in the suite, and not in each judge skill, makes the judge model a property of the evaluation: the same suite can be run with another judge, and a result records which one.

The judge connection replaces the model connection of the metric's skill, the local name in `model.connection` of its prompt implementation, for every call the suite makes; it does not add to it. That local name is therefore not used when the skill runs as a metric of the suite: it need not be bound in the environment the suite runs in, and an engine MUST NOT require it to be bound for the suite ([PGV047](../validation.md#pgv047)). Wherever the same skill is called otherwise than as a metric, its own model connection is used and is bound as usual. The judge connection itself MUST be bound in the environment, to a connection of the type [`model-provider`](connection.md#the-model-provider).

## Budgets

`budgets` limits what running the target costs. A suite whose cases exceed a budget fails, whatever its scores.

- `latency` is a **latency budget**: the longest latency allowed at each of the percentiles `p50`, `p90`, `p95` and `p99`, each a [duration](common.md#durations), over the latencies of the cases. A percentile that is not given is not limited. The percentile *p* of a set of latencies is the smallest latency of the set that at least *p* per cent of the latencies do not exceed, the nearest rank: of the latencies 1, 2, 3 and 9 seconds, `p50` is 2 seconds and `p90` is 9 seconds ([H-EVAL-9](../../semantics/host/evaluation.md#budgets)). The schema of a latency budget is [`common/latency-budget.schema.json`](../../schemas/common/latency-budget.schema.json); the [performance gate](policy.md#the-gates) uses it too.
- `costPerCase` is the largest mean cost of a case, an amount of money, compared without dividing ([H-EVAL-10](../../semantics/host/evaluation.md#budgets)).

### Money

An amount of money is an object with an `amount`, a non-negative integer number of the minor unit of the currency, and a `currency`, its three-letter code of ISO 4217: `{amount: 250, currency: EUR}` is 2.50 euros. For a currency without a minor unit, the amount is in its major unit. Money is never written as a fraction, so no amount is ever rounded. Two amounts are compared only when they have the same currency.

## Baseline

`baseline` compares the target with another version of itself: the version that the channel `channel` of the target points to in the environment the suite runs in. Which score record of the baseline version is used, and when the suite is run for it, is [H-EVAL-11](../../semantics/host/evaluation.md#baseline). The suite fails when the score of any metric of the candidate is lower than the score of the same metric of the baseline by more than `maxRegression`, a difference on the scale of scores, by default 0 ([H-EVAL-12](../../semantics/host/evaluation.md#baseline)). A baseline that names no channel is rejected by the schema.

## The result of a suite

A run of a suite gives a result for one version of the target. The suite **passes** when the score of every metric reaches its threshold, every budget holds and, with a baseline, no metric regresses by more than `maxRegression` ([H-EVAL-13](../../semantics/host/evaluation.md#the-verdict-and-the-score-record)). Every case of the dataset is run, and a run of a suite of which a case was not run, or did not end, fails: it does not pass and has no score record ([H-EVAL-1](../../semantics/host/evaluation.md#running-a-suite)).

What a host keeps of a run that completes is its **score record**, of the schema [`evals/score-record.schema.json`](../../schemas/evals/score-record.schema.json): the digests of the suite and of the target version, the version of the baseline, the score of every metric with the score of every case, the measured latencies and costs, and whether the suite passed ([H-EVAL-14](../../semantics/host/evaluation.md#the-verdict-and-the-score-record)).

## Static rules

The static rules of a suite — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern a suite are:

- [PGV015](../validation.md#pgv015) — Reference or name resolves to no manifest.
- [PGV016](../validation.md#pgv016) — Reference names a manifest of another kind.
- [PGV107](../validation.md#pgv107) — Dataset is not JSON Lines with a record.
- [PGV108](../validation.md#pgv108) — Record of the dataset is not valid.
- [PGV109](../validation.md#pgv109) — Record identifier is not unique.
- [PGV110](../validation.md#pgv110) — Record does not have the types of the target.
- [PGV021](../validation.md#pgv021) — Value is not assignable to the type that receives it.
- [PGV057](../validation.md#pgv057) — Deterministic metric has an effect.
- [PGV111](../validation.md#pgv111) — Model-judged metric is not a prompt skill.
- [PGV056](../validation.md#pgv056) — Skill that may not change anything declares a changing effect.
- [PGV051](../validation.md#pgv051) — Prompt skill does not declare model.invoke.
- [PGV112](../validation.md#pgv112) — Model-judged metric without a judge.
- [PGV047](../validation.md#pgv047) — Connection is not bound in the environment.
- [PGV113](../validation.md#pgv113) — Currency is not an ISO 4217 code.
- [PGV096](../validation.md#pgv096) — Channel does not exist in the environment.
