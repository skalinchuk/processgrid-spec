# The worked example: `sample-reception`

A complete package: the reception of a testing laboratory, which receives requests to analyse samples of water, soil, food and air filters, classifies each request, has a manager approve urgent work, checks the samples, prices the work, finds the methods and answers the person who submitted the request. It uses every manifest kind and is checked as a whole: every manifest against the schema of its kind, and every reference it makes against the files and manifests of the package ([what the checker checks](../../../tools/README.md#packages)).

This walk-through is informative. The rules are in the chapters it links to.

## Reading order

1. [The descriptor and the lockfile](#the-descriptor-and-the-lockfile)
2. [The shared types](#the-shared-types)
3. [Connections](#connections)
4. [Skills](#skills)
5. [Agents](#agents)
6. [The process](#the-process)
7. [The trigger](#the-trigger)
8. [The environment](#the-environment)
9. [The evaluation suite and its dataset](#the-evaluation-suite-and-its-dataset)
10. [The policy](#the-policy)
11. [What the example leaves out](#what-the-example-leaves-out)

## The descriptor and the lockfile

[`processgrid.yaml`](processgrid.yaml) is the `Package` manifest ([chapter](../../../docs/manifests/package.md)). Its `manifests` lists the directories that hold the other manifests; the files under [`types/`](types/), [`prompts/`](prompts/), [`src/`](src/) and the dataset are not manifests, and are part of the package because manifests refer to them. It depends on one package, [`lab-records`](../lab-records/README.md), with the range `^1.3`, and exports the process, the classifier and one skill.

`lab-records` is the package of the records database of the laboratory. It declares the connection type `lab-records/lims`, with its configuration schema in a file and its two secrets, and the effect `lab-records/request.register`. A connection type and an effect of another package are how a package extends the core ([Extension points](../../../docs/manifests/package.md#extension-points)). It also holds and exports the skill `register-request`, which opens the record of a request; the process of this package uses it, and the skills of this package that read the database name the same connection type.

[`processgrid.lock`](processgrid.lock) pins `lab-records` to the version selected, `1.3.0`, and to its [package digest](../../../docs/versioning.md#the-digest-of-a-package): the SHA-256 hash of the canonical JSON of its descriptor with the digests of its other files. Its `references` records the one reference of this package that resolves to a manifest of another package: `register-request@^1`, in the step `register`, resolves to version `1.0.0` of the skill in `lab-records`, with its [manifest digest](../../../docs/versioning.md#the-digest-rule). Every other reference resolves to a manifest of this package, which the package digest already covers, and is not recorded. The digests are real: the checker computes them and compares them with the lockfile, so a change to any file of `lab-records`, or a reference added, removed or changed, without a new lockfile fails the checks.

## The shared types

[`types/request.schema.json`](types/request.schema.json) holds the types several manifests share, as `$defs` of one schema of the [type profile](../../../profiles/json-schema-profile.md): a `Request` with its `Submitter` and `Sample`s, the `Matrix` of a sample, the `Category` and `Classification` of a request, the `Acceptance` of a sample, a `Method`, a `Quote` in integer minor units, the `Reply`, and the `Verdict` of a guardrail. A manifest refers to one with `$ref: ../types/request.schema.json#/$defs/Request`, resolved against the directory of the manifest ([Types](../../../docs/manifests/common.md#types)).

[`types/evaluation.schema.json`](types/evaluation.schema.json) holds the input and the output of the two metrics, by the [metric contract](../../../docs/manifests/eval-suite.md#the-metric-contract): the `case` and the `observation` in, a `score` from 0 to 1 out. It refers in turn to the request types.

## Connections

Three `Connection` manifests ([chapter](../../../docs/manifests/connection.md)) in [`connections/`](connections/):

- [`lims-reception`](connections/lims-reception.yaml), of the type `lab-records/lims`: host and database in `configuration`, the user and the password only as secret references;
- [`reception-model`](connections/reception-model.yaml), of the built-in type `model-provider`, on a dated snapshot of a model;
- [`judge-model`](connections/judge-model.yaml), another model, through which the evaluation judges.

No skill or agent names these manifests. They name local names, `lims` and `lab-model`, and the environment binds the names to the connections.

## Skills

Six `Skill` manifests ([chapter](../../../docs/manifests/skill.md)) in [`skills/`](skills/), with two implementations, and the skill `register-request` of `lab-records`:

| Skill | Implementation | Effects | Used by |
| --- | --- | --- | --- |
| [`register-request`](../lab-records/skills/register-request.yaml), of `lab-records` | `code` | `database.write`, `network.write`, `lab-records/request.register` | the process |
| [`check-sample-acceptance`](skills/check-sample-acceptance.yaml) | `code` | none | the process, in a `map` |
| [`estimate-quote`](skills/estimate-quote.yaml) | `code` | `database.read`, `network.read` | the process, in a `parallel` branch |
| [`lookup-methods`](skills/lookup-methods.yaml) | `code` | `database.read`, `network.read` | the process, and the reply writer as a tool |
| [`check-reply`](skills/check-reply.yaml) | `prompt` | `model.invoke` | the reply writer, as its output guardrail |
| [`match-category`](skills/match-category.yaml) | `code` | none | the suite, as a deterministic metric |
| [`judge-reason`](skills/judge-reason.yaml) | `prompt` | `model.invoke` | the suite, as a model-judged metric |

The `code` skills run on the `typescript` runtime: their `source` names a module of their package, [`src/reception.js`](src/reception.js) or [`src/metrics.js`](src/metrics.js) here and [`src/records.js`](../lab-records/src/records.js) in `lab-records`, and their `function` an export of it. No module loads another file of its package, so no skill lists an `include`; the bytes of the module enter the digest of every skill that names it, and a change to a module is a change to those skills. How an engine calls such a function is defined by each engine; the modules say what they assume.

`register-request` creates a record, and an engine delivers an invocation again when it does not know whether an earlier delivery acted: after a timeout, or when the reply of the executor was lost. Every delivery of one invocation carries the same [idempotency key](../../../semantics/events.md#the-idempotency-key) ([E-KEY-3](../../../semantics/events.md#the-idempotency-key)), so the function registers the request under that key, with an insert that does nothing when a record with the key exists, and then reads the record back. A second delivery therefore creates no second record and returns the number of the first; a test of the checker runs the function twice for one invocation, with the first reply lost, against a fake of the database. The `prompt` skills keep their templates in [`prompts/`](prompts/), with `{{ name }}` placeholders bound by `variables` to expressions over `input`; `judge-reason` tests with `has(…)` whether the run it judges produced an output before it reads it.

## Agents

Two `Agent` manifests ([chapter](../../../docs/manifests/agent.md)) in [`agents/`](agents/):

- [`request-classifier`](agents/request-classifier.yaml) reads a `Request` and returns a `Classification`, whose `category` is an enum: `routine-analysis`, `urgent-analysis` or `out-of-scope`. It calls no skills, and its policy allows two turns and 20 000 tokens.
- [`reply-writer`](agents/reply-writer.yaml), the answering agent, writes the `Reply`. It may call `lookup-methods`, and no other skill; its policy bounds turns, cost and tokens, and its output guardrail `check-reply` stops a reply that promises a result, a date or a price it should not.

Both keep their instructions in [`prompts/`](prompts/), as literal Markdown.

## The process

[`processes/sample-request.yaml`](processes/sample-request.yaml) is the `Process` ([chapter](../../../docs/manifests/process.md)). It uses eight of the ten step kinds:

```text
register (skill) → assess (agent) → route (branch)
  out-of-scope   → outOfScope (end, fail: request-out-of-scope)
  urgent-analysis → approveUrgent (human) → afterApproval (branch)
                      approved → markUrgent (set) → checkSamples
                      default  → checkSamples
  default        → checkSamples (map: check (skill) → checked (end))
checkSamples → prepare (parallel: quote | methods) → answer (agent) → done (end)
```

- `register` opens the record of the request through the skill of `lab-records`, with three attempts and a growing backoff; its input is the part of the request that the records database keeps. The attempts are safe because the skill acts once for each invocation, however often it is delivered.
- `assess` runs the classifier; `route` branches on its enum output. The first case that holds wins, and `default` is required.
- `approveUrgent` is the human approval: a manager of the group `lab-managers` decides whether the request displaces planned work. The task is due in an hour; after four hours without an answer, `onTimeout` completes the step with a stated answer, so that the request is handled as routine rather than left waiting.
- `markUrgent` changes the state, whose type is declared with its `initialState`; later steps read `state.priority`.
- `checkSamples` runs `check-sample-acceptance` once for each sample, four at a time, with the sample under the name `sample`.
- `prepare` prices the request and finds its methods at the same time; its output holds the output of each branch under the branch's name.
- `answer` runs the reply writer with everything the earlier steps produced. It reads only steps that complete on every path to it: not `approveUrgent`, which is why the decision is carried in the state. When it fails, `onError` turns the failure into the declared error type `reply-not-written`.

## The trigger

[`triggers/portal-submission.yaml`](triggers/portal-submission.yaml) is a `webhook` trigger ([chapter](../../../docs/manifests/trigger.md)): the submission portal posts each request, signed with an HMAC whose secret is named and never written. Its payload type is the `Request`, and the input of the run is the payload. It targets the process through the channel `stable`, never through a version.

## The environment

[`environments/prod.yaml`](environments/prod.yaml) is the `Environment` ([chapter](../../../docs/manifests/environment.md)). It binds the local names `lims`, `lab-model` and `judge-model` to the three connections, names the secret store and its prefix, lists `group:lab-managers` as the one principal, against which the human approval resolves its assignee, points the channel `stable` of the process and of both agents at `1.0.0`, allows exactly the effects the skills declare, and keeps inputs and outputs in full, which the drift gate of the policy needs.

## The evaluation suite and its dataset

[`evals/classification-accuracy.yaml`](evals/classification-accuracy.yaml) is the `EvalSuite` ([chapter](../../../docs/manifests/eval-suite.md)). It evaluates the classifier on the dataset [`evals/classification.jsonl`](evals/classification.jsonl), one record per line in the [record format](../../../schemas/evals/record.schema.json): six cases, each with the `expected` classification. Every metric scores every case ([the metric contract](../../../docs/manifests/eval-suite.md#the-metric-contract)), so every case gives the deterministic metric an expected category to compare with, and a classifier that sorts every case right reaches its threshold of 0.9; a test of the checker runs [`src/metrics.js`](src/metrics.js) over the dataset with ideal answers and compares the mean with the threshold. `category-match` is deterministic, `reason-sound` model-judged through the judge connection; the suite has budgets of latency and cost per case, and must not fall more than 0.02 behind the version on `stable`.

## The policy

[`policies/production-promotion.yaml`](policies/production-promotion.yaml) is the `Policy` ([chapter](../../../docs/manifests/policy.md)) of `prod`: the static gate with warnings failing it, the evaluation gate with the suite above, the security gate, and a drift gate that compares a week of production runs, scored by `reason-sound`, with the score in evaluation.

## What the example leaves out

The checker of this repository checks the schemas and the references of the package. The other static rules — the types of expressions, assignability between the steps, the effects an environment permits — are defined in the chapters and are checked by engines; the example is written to satisfy them, but nothing in this repository proves that it does. The step kinds `subprocess` and `wait`, the `composite` and `remote` implementations, and the other trigger types are shown in [`examples/valid/`](../../valid/).
