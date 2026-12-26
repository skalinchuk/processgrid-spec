# Drift

How a host watches the versions that the channels of an environment point to for **drift**: whether a version, scored on its live runs, still scores as it did when it was evaluated. This chapter says what is compared with what, in which windows of time, what a gap in the runs does, when a fall in a score is a **breach** of the drift gate's threshold, and what the event `drift.breached` that the host then records holds, so that a process can react to it through a [`state` trigger](triggers.md#state). The `drift` gate of a policy and its thresholds are defined in [Policy](../../docs/manifests/policy.md#the-gates); its result in [Gate results](lifecycle.md#gate-results); how a suite is run and scored in [Evaluation](evaluation.md); the version and the canary version of a channel in [Canaries and shadow runs](rollouts.md).

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The rules were proposed in [RFC 0013](../../rfcs/0013-drift-breach.md). Every rule binds a host. The [`eval` cases](../../conformance/README.md#eval) of the conformance suite that give a timeline cite them.

## Contents

- [What is compared](#what-is-compared)
- [Windows](#windows)
- [Drift and its threshold](#drift-and-its-threshold)
- [The event](#the-event)
- [Rules no case shows](#rules-no-case-shows)

## What is compared

The **drift gate** of an environment is the `drift` member of the `gates` of the policy that applies to it; its `suite` is the **drift suite**, and its `metrics` are the **drift metrics**.

**H-DRIFT-1. Watched versions.** When the policy that applies to an environment has a drift gate, a host MUST watch every version of a process or an agent that is the version or the canary version of a channel of the environment ([H-ROLL-2](rollouts.md#the-canary-and-the-shadow-of-a-channel)) and that the drift suite targets: the suite's `target` names its process or agent and its range admits the version. A version that is only the shadow of a channel is not watched. Without a drift gate, or without a policy, a host watches no version of the environment and MUST NOT record a `drift.breached` for it.

**H-DRIFT-2. The release baseline.** The **release baseline** of a watched version is, for each drift metric, its score in the latest score record ([H-EVAL-14](evaluation.md#the-verdict-and-the-score-record)) that the host keeps against the digest of the version, obtained in the environment with a suite of the digest of the drift suite, that passed ([H-EVAL-13](evaluation.md#the-verdict-and-the-score-record)). A score record of a window of a canary ([H-ROLL-6](rollouts.md#analysis-of-a-canary)) is not one. A scheduled re-evaluation — a later run of the suite for the version, whatever started it — keeps a new score record: when it passes, it is the release baseline of every window that begins after it was kept, and when it fails, the release baseline stays what it was; that the re-evaluation failed counts against the evaluation gate ([H-GATE-2](lifecycle.md#gate-results)), not as drift. A watched version without a passing score record has no release baseline.

**H-DRIFT-3. Live runs.** The drift of a watched version is measured on its **live runs**: the runs of the version in the environment, through whatever channel or request they were started, whose final event is `run.completed` or `run.failed`. A shadow run ([H-ROLL-11](rollouts.md#shadow-runs)) and a run that a host starts for a record of a suite ([H-EVAL-1](evaluation.md#running-a-suite)) are not live runs. A host MUST score every live run of a window that it scores at all ([H-DRIFT-5](#windows)), and MUST NOT score a sample of them instead. What is compared with the release baseline is the score of the drift metrics over these runs and nothing else: a measure of the distribution of inputs or outputs that no drift metric scores, such as how often a member takes a value, is not drift in the sense of this chapter, and a host MUST NOT record a `drift.breached` for it.

## Windows

**H-DRIFT-4. Windows.** A host MUST measure the drift of a watched version in **windows**. The first window begins when the version becomes watched in the environment — when a move makes it the version or the canary version of a channel while it was neither of any other channel of the environment, or when a policy with a drift gate starts to apply — and every window lasts the `window` of the drift gate as the policy gives it when the window begins, and is followed at once by the next. The host MUST analyse a window when it ends, and at no other time. The **runs of a window** are the live runs whose final event has a `time` at or after the start of the window and before its end: a run that ends exactly at the end of a window belongs to the next. When the version stops being watched, the window that has not ended is not analysed; when it is watched again, a new first window begins.

**H-DRIFT-5. The score of a window.** For a window that has at least `minRuns` runs, 1 when the drift gate does not give it, and whose version had a release baseline when the window began, the host MUST score every run of the window by every drift metric as a record of the drift suite: the identifier of the run as `id`, its input as `input` and no `expected`; its observation built from its history by [H-EVAL-2](evaluation.md#running-a-suite); the skill of the metric called by [H-EVAL-3](evaluation.md#metrics) and its answer read by [H-EVAL-4](evaluation.md#metrics) and [H-EVAL-5](evaluation.md#metrics). The **score of a drift metric over the window** is the aggregate of the scores of its runs by the metric's `aggregate` ([H-EVAL-7](evaluation.md#scores)). The other metrics of the suite are not called, and its thresholds, budgets and baseline take no part.

## Drift and its threshold

**H-DRIFT-6. Drift and its threshold.** The **drift** of a drift metric in a window is its release baseline less its score over the window, when that is greater than 0, and 0 otherwise: how far the metric fell, never how far it rose. A drift metric **breaches** when its drift is greater than the `maxDrift` of the drift gate as the policy gives it when the window begins: a metric that falls by exactly `maxDrift` does not breach, as a score exactly at its threshold passes ([H-EVAL-8](evaluation.md#scores)) and a metric that falls by exactly `maxRegression` does not regress ([H-EVAL-12](evaluation.md#baseline)). Every value is exact and every comparison is made as [H-EVAL-6](evaluation.md#scores) says. The drift that a result of the drift gate holds for each metric ([H-GATE-1](lifecycle.md#gate-results)) is this drift, over the live runs that ended within `window` before the gate ran.

**H-DRIFT-7. The verdict of a window.** The analysis of a window decides one verdict, and the host MUST decide it so:

- `insufficient` when the window has fewer than `minRuns` runs, or its version had no release baseline when it began: nothing is scored and nothing is compared;
- otherwise `breached` when at least one drift metric breaches (H-DRIFT-6);
- otherwise `held`.

**H-DRIFT-8. A gap.** A **gap** is a time in which no live run of a watched version ends. A host MUST NOT fill a gap: the runs of a window count in that window and in no other, a score is never carried over from an earlier window nor estimated, and a window that a gap leaves `insufficient` MUST NOT be taken as `breached` or as `held`. The version stays as the latest window that was not `insufficient` left it: a gap neither starts a breach nor ends one.

## The event

**H-DRIFT-9. The event.** At the end of a window whose verdict is `breached`, the host MUST record the event `drift.breached` when the latest earlier window of the same watch whose verdict was not `insufficient` was `held`, or when there is no such window; and MUST NOT record one at any other time. A version whose windows breach one after another therefore has one event, and a second only after a window that held, however many `insufficient` windows lie between them.

**H-DRIFT-10. The payload.** An event `drift.breached` MUST be valid against [`host-event.schema.json`](../../schemas/semantics/host-event.schema.json), and holds:

| Member | Content |
| --- | --- |
| `type` | `drift.breached`. |
| `time` | When the host recorded the event, at or after the end of the window. |
| `environment` | The environment. |
| `target` | The kind and the name of the process or the agent, the version and its digest. |
| `suite` | The name and the digest of the drift suite. |
| `policy` | The name of the policy whose drift gate applied. |
| `window` | The `start` and the `end` of the window. |
| `runs` | The number of the runs of the window. |
| `maxDrift` | The `maxDrift` of H-DRIFT-6, as an exact score. |
| `metrics` | For every drift metric: its `score` over the window (H-DRIFT-5), its `baseline` (H-DRIFT-2) and its `drift` (H-DRIFT-6), each an exact score, and whether it `breached`. |

The host MUST keep every event `drift.breached` it records with the digest of the version, and MUST NOT change it afterwards. A `state` trigger that names `drift-breached` fires for it ([H-TRIG-40](triggers.md#state)).

**H-DRIFT-11. A breach acts only through triggers.** Recording a `drift.breached` MUST NOT move, set or remove a pointer of a channel, change the lifecycle state of the version, or be a result of a gate. A process reacts to a breach only through a `state` trigger that watches it, and what it does — a rollback, an abort of a canary, a message to a person — is a request it makes like any other. A `state` trigger names a process and fires only for the breaches of the versions of that process ([H-TRIG-40](triggers.md#state)), so a breach of a version of an agent is recorded and kept like any other, but no trigger fires for it and nothing reacts to it; whether a `state` trigger should name an agent is an unresolved question of [RFC 0013](../../rfcs/0013-drift-breach.md#unresolved-questions).

## Rules no case shows

An [`eval` case](../../conformance/README.md#eval) with a timeline gives the passing or failing score record of the version, when its watch began, the live runs that ended with the time of each and the answer each drift metric gave it, and expects the events `drift.breached` the host records up to a time it gives. The rules below are about what lies outside that, and are listed with the reason; every other rule of this chapter is cited by an eval case.

<!-- engine-tested -->
| Rule | Why no case shows it |
| --- | --- |
| `H-DRIFT-3` | A case gives the live runs of the version as its timeline; which of the runs a host holds are live runs, and that it scores all of them rather than a sample, is shown by no case. |
| `H-DRIFT-11` | A case expects the events a host records; that recording one moves no pointer, changes no state and gives no gate result is shown by no case. |
