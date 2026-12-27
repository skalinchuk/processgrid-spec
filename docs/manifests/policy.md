# Policy

A `Policy` manifest says what a version of a process or an agent must have passed before a channel of an environment may point to it: which **gates** are required, and at which thresholds. A policy is how `staging` can ask for less than `prod`. The schema is [`policy.schema.json`](../../schemas/policy.schema.json).

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. It builds on the [shared definitions](common.md), on [Versions of manifests](../versioning.md), which defines the lifecycle and the channels a policy governs, and on [EvalSuite](eval-suite.md). The examples come from the laboratory of the other chapters; complete policies are in [`examples/valid/policy/`](../../examples/valid/policy/).

## Contents

- [The manifest](#the-manifest)
- [The gates](#the-gates)
- [Promotion](#promotion)
- [Canary analysis](#canary-analysis)
- [Static rules](#static-rules)

## The manifest

`Policy` is not a versioned kind: its `metadata` is [`metadata.schema.json`](../../schemas/common/metadata.schema.json), and a policy is identified by its name.

```yaml
apiVersion: processgrid/v1alpha1
kind: Policy
metadata:
  name: production-promotion
spec:
  environments:
    - prod
  gates:
    static:
      failOnWarnings: true
    unit: {}
    evaluation:
      suites:
        - classification-accuracy
        - intake-end-to-end
    security:
      maxSeverity: low
    performance:
      suites:
        - intake-end-to-end
      latency:
        p95: 30s
      maxErrorRate: 0.01
    drift:
      suite: classification-accuracy
      metrics:
        - reasoning-sound
      window: 3d
      minRuns: 200
      maxDrift: 0.05
```

| Member of `spec` | Required | Meaning |
| --- | --- | --- |
| `environments` | yes | The names of the environments the policy applies to. |
| `allowUnreleased` | no | Whether a channel of these environments may point to a version that is `verified` but not yet `released`; by default `false`. A development environment typically allows it. |
| `gates` | yes | The required gates, each with its thresholds. |
| `canary` | no | The [canary analysis](#canary-analysis): how the canaries of the channels of these environments are promoted or aborted. |

A gate is required when it is a member of `gates`; a gate without thresholds of its own is written as the empty object, `unit: {}`. A gate that is not listed is not required. `gates` has exactly the seven members below and no other: a policy that names any other gate is rejected by the schema.

## The gates

| Gate | Passes when | Thresholds |
| --- | --- | --- |
| `static` | The version is valid under its schema and the static gate reports no diagnostic of severity `error`. | `failOnWarnings`: a `warning` fails it too; by default `false`. |
| `unit` | The tests that the package provides for the version pass. | `minPassRate`, the smallest proportion of tests that pass; by default 1. |
| `simulation` | The scenarios that the package provides for the version, runs in which skills and agents are replaced by simulated results so that nothing outside the engine is changed, end as each scenario expects. | `minPassRate`, as for `unit`. |
| `evaluation` | Every listed [suite](eval-suite.md) whose target names the version and whose range admits it [passes](eval-suite.md#the-result-of-a-suite) in the environment, and at least one listed suite does target it. | `suites`, the names of the suites; their own thresholds, budgets and baselines apply. |
| `security` | No finding of the security checks of the version is more severe than `maxSeverity`. | `maxSeverity`: `none`, `low`, `medium` or `high`. A `critical` finding always fails it. |
| `performance` | The version, run with the inputs of the datasets of the listed suites, keeps within every percentile `latency` gives, a latency at its limit holding, and, with `maxErrorRate`, fails in no larger a proportion of runs than `maxErrorRate`, compared exactly; a threshold that is not given limits nothing, and a run of a suite that fails passes nothing ([H-EVAL-15](../../semantics/host/evaluation.md#the-verdict-and-the-score-record)). | `suites`; `latency`, a [latency budget](eval-suite.md#budgets); `maxErrorRate`, from 0 to 1. |
| `drift` | Scored by the listed metrics of the suite, the runs of the version in the environment during `window` score no more than `maxDrift` below the version's score in evaluation, for every listed metric. | `suite`; `metrics`; `window`, a duration; `minRuns`, by default 1; `maxDrift`, from 0 to 1; `sample`, greater than 0 and at most 1, by default 1; `reevaluate`, by default `false`; `distribution`, the thresholds, from 0 to 1, of the measures `branches`, `toolCalls`, `tokens`, `overrides` and, by member of the input, `inputs`. |

Further rules for the gates:

- **`static`.** The static gate is the one gate whose result depends on nothing but the manifests: it is what moves a version from `draft` to `validated`. Listing it in a policy adds the choice of `failOnWarnings`.
- **`unit` and `simulation`.** How a package provides tests and scenarios is not yet part of this specification. A version for which the package provides none passes neither gate: a required gate is never passed for want of anything to check.
- **`security`.** The security checks are those the engine or its host runs on a version: what its effects permit, the secrets and connections it uses, and known weaknesses of its code artifacts. A finding has one of the severities `low`, `medium`, `high` and `critical`. Which checks are run is not yet part of this specification; the scale and the threshold are.
- **`performance`.** Each record of the datasets is one run. The latency of a run is measured as for an [evaluation](eval-suite.md#metrics); a run counts against `maxErrorRate` when it fails.
- **`drift`.** The runs are those of the version, through any channel, that ended in the environment within `window` before the gate runs and are sampled — every run when `sample` is 1, as by default, and otherwise those whose sampling bucket, computed from the identifier of the run, is less than `sample` times 10 000 ([H-DRIFT-12](../../semantics/host/drift.md#the-sources)); each is a case whose record has the run's input and no `expected`, and whose observation is what the history of the run recorded. The listed metrics MUST be able to score a case without `expected`. The score of each metric over the runs is compared with its score in the latest passing evaluation of the version by that suite. With fewer than `minRuns` runs the gate fails. A drift gate is how a version that was tried through a canary earns its place as the version of a channel: it is not checked when a version is admitted to limited traffic — as a canary version of more than 0 % and less than 100 %, or as a shadow version — and it is checked, with every other gate, when a move makes the version the version of a channel, by a move of the pointer or by the promotion of the canary, and then reads the live runs the canary had ([H-ROLL-1](../../semantics/host/rollouts.md#the-canary-and-the-shadow-of-a-channel)). While a version is the version or the canary version of a channel, the host also watches it window by window, from three sources, and records the event `drift.breached` when one of them breaches: **online sampling**, when a listed metric, scored over the sampled live runs of a window, falls more than `maxDrift` below its release baseline, the score of the latest passing evaluation kept before the watch began; with `reevaluate` true, a **scheduled re-evaluation**, the suite run again for the version on its dataset at the end of every window, when a listed metric falls so in it; and, for every measure `distribution` names, **distribution monitoring**, when the live runs of a window lie further from those of the first window of the watch with at least `minRuns` runs, the baseline captured at release, than the threshold of the measure — the shares of runs whose path holds each step (`branches`) or that called each skill (`toolCalls`), their mean token usage (`tokens`), the share of runs in which a person refused a call the version asked for (`overrides`), and the values of each member of the input `inputs` names. A value exactly at its threshold does not breach, and a process can react to the event through a `state` trigger ([Drift](../../semantics/host/drift.md)). The gate itself, when it runs, reads the sampled runs and the metrics only.

A gate result records the gate, the values it measured that the thresholds above are compared with, when it ran, and the digests of the version and of every suite it ran. It does not record whether the gate passed: that depends on the thresholds, so each policy decides it at its own, and one result of the static gate with one warning passes a policy without `failOnWarnings` and fails one with it ([H-GATE-1, H-GATE-2](../../semantics/host/lifecycle.md#gate-results)). [Lifecycle](../versioning.md#lifecycle) says how a transition refers to these results.

## Promotion

**Promotion** is pointing a [channel](../versioning.md#channels) of an environment at a version. A version **satisfies** the policy of an environment when it has a passing result, at the thresholds of the policy, for every gate the policy requires. A result obtained in another environment counts only for the gates whose result does not depend on the environment: `static`, `unit`, `simulation` and `security`. A result of the `evaluation`, `performance` or `drift` gate counts only in the environment it was obtained in, because it depends on the connections and the runs of that environment. An environment to which no policy applies requires no gate, and every `validated` version satisfies it.

That a channel is moved only to a version that satisfies the policy of its environment, and the lifecycle states a version must be in, widened by `allowUnreleased`, are required in [Lifecycle](../versioning.md#lifecycle). They are checked when a pointer moves, so that tightening a policy leaves the pointers that stand where they are ([H-GATE-6](../../semantics/host/lifecycle.md#promotion)). A version admitted to limited traffic — the canary version of a channel at more than 0 % and less than 100 %, or its shadow version — satisfies the policy with every gate but `drift`, whose evidence it can only gather there ([H-ROLL-1](../../semantics/host/rollouts.md#the-canary-and-the-shadow-of-a-channel)).

## Canary analysis

`canary` decides how the host analyses the [canary](environment.md#canary-and-shadow) of every channel of the environments the policy applies to. Without it, a canary is never analysed, and stays until a move changes it.

```yaml
canary:
  suites:
    - intake-live-quality
  window: 1h
  minRuns: 200
  maxErrorRate: 0.02
```

| Member | Required | Meaning |
| --- | --- | --- |
| `suites` | yes | The names of the [suites](eval-suite.md) whose metrics score the runs of a window, each the name of an `EvalSuite`, which resolves as the suites of a gate do ([PGV015](../validation.md#pgv015)): those whose target names the process or agent of the channel and whose range admits the canary version. Their own thresholds, budgets and baselines apply; their metrics MUST be able to score a case without `expected`, because a run of a window has none. |
| `window` | yes | The length of a window, a duration greater than zero. The first window begins with the move that set the canary or when the analysis came into force, whichever is later; a change of the analysis ends the window that has not ended without analysing it, and the next window begins at the change ([H-ROLL-5](../../semantics/host/rollouts.md#analysis-of-a-canary)). |
| `minRuns` | no | The smallest number of runs in a window for its analysis to decide; by default 1. |
| `maxErrorRate` | yes | The largest proportion, from 0 to 1, of the runs of a window that may fail for the canary to be promoted. |

At the end of each window, the runs assigned to the canary that ended within it are scored by the suites, as an evaluation of the canary version whose records are those runs, and the window decides one verdict ([H-ROLL-5 to H-ROLL-7](../../semantics/host/rollouts.md#analysis-of-a-canary)): `wait` with fewer than `minRuns` runs; otherwise `promote` when every suite passes and no more than `maxErrorRate` of the runs failed; otherwise `abort`. A value exactly at its threshold does not stop a promotion, as for the gates. A promotion moves the version of the channel to the canary version and is checked as every move is; an abort removes the canary ([Promotion and abort](../../semantics/host/rollouts.md#promotion-and-abort)).

## Static rules

The static rules of a policy — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern a policy are:

- [PGV015](../validation.md#pgv015) — Reference or name resolves to no manifest.
- [PGV114](../validation.md#pgv114) — More than one policy applies to an environment.
- [PGV116](../validation.md#pgv116) — Performance gate has no threshold.
- [PGV115](../validation.md#pgv115) — Drift gate names a metric its suite does not have.
- [PGV085](../validation.md#pgv085) — Duration must be greater than zero, the `window` of the canary analysis among them.
- [PGV106](../validation.md#pgv106) — Drift gate without payloads kept in full.
- [PGV117](../validation.md#pgv117) — Drift gate's suite is not in an evaluation gate.
