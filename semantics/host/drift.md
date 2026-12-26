# Drift

How a host watches the versions that the channels of an environment point to for **drift**: whether a version still behaves as it did when it was released. Three **sources** feed one timeline of windows for each watched version: a **scheduled re-evaluation** of the version against the dataset of the drift suite, **online sampling**, the drift metrics scoring a fraction of its live runs, and **distribution measures**, how its live runs are spread over branches, tool calls, token usage, human overrides and values of their inputs, against a baseline captured at its release. This chapter says what each source compares with what, in which windows of time, what a gap in the runs does, when a source **breaches** a threshold of the drift gate, and what the event `drift.breached` that the host then records holds, so that a process can react to it through a [`state` trigger](triggers.md#state). The `drift` gate of a policy and its thresholds are defined in [Policy](../../docs/manifests/policy.md#the-gates); its result in [Gate results](lifecycle.md#gate-results); how a suite is run and scored in [Evaluation](evaluation.md); the version and the canary version of a channel in [Canaries and shadow runs](rollouts.md).

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The rules were proposed in [RFC 0013](../../rfcs/0013-drift-breach.md). Every rule binds a host. The [`eval` cases](../../conformance/README.md#eval) of the conformance suite that give a timeline cite them.

## Contents

- [What is compared](#what-is-compared)
- [The sources](#the-sources)
- [Windows](#windows)
- [Drift and its threshold](#drift-and-its-threshold)
- [Distribution measures](#distribution-measures)
- [The verdicts of a window](#the-verdicts-of-a-window)
- [The event](#the-event)
- [Test vectors of sampling](#test-vectors-of-sampling)
- [Rules no case shows](#rules-no-case-shows)

## What is compared

The **drift gate** of an environment is the `drift` member of the `gates` of the policy that applies to it; its `suite` is the **drift suite**, and its `metrics` are the **drift metrics**.

**H-DRIFT-1. Watched versions.** When the policy that applies to an environment has a drift gate, a host MUST watch every version of a process or an agent that is the version or the canary version of a channel of the environment ([H-ROLL-2](rollouts.md#the-canary-and-the-shadow-of-a-channel)) and that the drift suite targets: the suite's `target` names its process or agent and its range admits the version. A version that is only the shadow of a channel is not watched. Without a drift gate, or without a policy, a host watches no version of the environment and MUST NOT record a `drift.breached` for it. A **watch** of a version is the time from when it becomes watched in the environment ([H-DRIFT-4](#windows)) until it stops being watched; the move or the apply that begins it is the **release** of the version to the environment.

**H-DRIFT-2. The release baseline.** The **release baseline** of a watch is, for each drift metric, its score in the latest score record ([H-EVAL-14](evaluation.md#the-verdict-and-the-score-record)) that passed ([H-EVAL-13](evaluation.md#the-verdict-and-the-score-record)) and that the host kept against the digest of the version, obtained in the environment with a suite of the digest of the drift suite, before the watch began. The host MUST capture it when the watch begins and MUST keep it unchanged for the whole watch: a run of the suite for the version that the host keeps a score record of during the watch, whether it passes or fails and whatever started it, does not change it, and only the next watch of the version captures it again. A score record of a window of a canary ([H-ROLL-6](rollouts.md#analysis-of-a-canary)) is not one, and neither is a scheduled re-evaluation ([H-DRIFT-13](#the-sources)), which keeps no score record. A watch without such a score record has no release baseline.

**H-DRIFT-3. Live runs.** The **live runs** of a watched version are the runs of the version in the environment, through whatever channel or request they were started, whose final event is `run.completed` or `run.failed`. A shadow run ([H-ROLL-11](rollouts.md#shadow-runs)) and a run that a host starts for a record of a suite ([H-EVAL-1](evaluation.md#running-a-suite)), a scheduled re-evaluation's among them, are not live runs. What a host compares, and what it records a `drift.breached` for, is what the three sources of this chapter give and nothing else.

## The sources

The **sources** of a drift gate are `sampling`, which every drift gate has; `evaluation`, when its `reevaluate` is true; and `distribution`, when its `distribution` names at least one measure.

**H-DRIFT-12. Online sampling.** The **sampling bucket** of a run is a whole number from 0 to 9999 computed from the identifier of the run alone: the eight bytes of the SHA-256 hash of the identifier written in UTF-8 that follow its first eight — its ninth to sixteenth bytes — read as an unsigned integer with the most significant byte first, modulo 10 000. A live run is **sampled** when its sampling bucket is less than the `sample` of the drift gate, 1 when the gate does not give it, times 10 000: at 1 every live run is sampled, and a run whose sampling bucket is exactly `sample` times 10 000 is not. The `sample` is the one the policy gives when the window of the run begins. A host MUST compute the sampling bucket so, and nothing else — not the input, the time, the channel or the host — takes part in it; it MUST score the sampled runs of a window by [H-DRIFT-5](#windows), and MUST NOT call the skill of a drift metric for a live run that is not sampled. The sampling bucket is read from other bytes of the hash than the bucket of a canary ([H-ROLL-3](rollouts.md#assignment)) so that which runs are sampled does not depend on which were assigned to a canary: from the same bytes, a sample of 10 % of the runs of a channel with a canary of 50 % would hold runs of the canary version only.

**H-DRIFT-13. Scheduled re-evaluation.** When the drift gate has `reevaluate` true, the host MUST, at the end of every window of a watch, run the drift suite for the version in the environment, the **scheduled re-evaluation** of the window, by the rules of evaluation for one run of a suite: one run of the version for each record of the suite's dataset ([H-EVAL-1](evaluation.md#running-a-suite)), its observation ([H-EVAL-2](evaluation.md#running-a-suite)), and, for every record whose run completed or failed, the call of the skill of every drift metric and its answer ([H-EVAL-3](evaluation.md#metrics) to [H-EVAL-5](evaluation.md#metrics)); the score of each drift metric in the re-evaluation is the aggregate of its scores by the metric's `aggregate` ([H-EVAL-7](evaluation.md#scores)). The other metrics of the suite are not called, and its thresholds, budgets and baseline take no part. A run of a record that could not be started, was cancelled or had not ended when the re-evaluation ended leaves the re-evaluation **without scores**, as it leaves a run of a suite without a score record. A scheduled re-evaluation is a run of the suite that the host starts by this rule, and no other run of the suite is one. The host MUST keep the scores of a scheduled re-evaluation with its window and apart from the score records of evaluation: they are never a release baseline (H-DRIFT-2), never the baseline of a run of a suite ([H-EVAL-11](evaluation.md#baseline)) and never a result of a gate. Without `reevaluate`, or with it false, the host runs no scheduled re-evaluation.

**H-DRIFT-14. The distribution baseline.** The **baseline window** of a watch is its first window ([H-DRIFT-4](#windows)) that has at least `minRuns` live runs, 1 when the drift gate does not give it, sampled or not; its live runs are the **distribution baseline** of the watch. When the drift gate has a distribution measure, the host MUST capture the distribution baseline at the end of the baseline window — for each of its runs what the measures of [H-DRIFT-15](#distribution-measures) read: the input of the run, its observation built from its history by [H-EVAL-2](evaluation.md#running-a-suite), and whether it was overridden — and MUST keep it unchanged for the whole watch; only the next watch captures it again. A window before the baseline window compares nothing for the source `distribution`. The baseline is the traffic of the version right after its release, and not the records of the drift suite's dataset, which are chosen to cover cases rather than to occur as often as they do in the environment.

## Windows

**H-DRIFT-4. Windows.** A host MUST measure the drift of a watched version in **windows**. The first window begins when the version becomes watched in the environment — when a move makes it the version or the canary version of a channel while it was neither of any other channel of the environment, or when a policy with a drift gate starts to apply — and every window lasts the `window` of the drift gate as the policy gives it when the window begins, and is followed at once by the next. The host MUST analyse a window when it ends, and at no other time. The **runs of a window** are the live runs whose final event has a `time` at or after the start of the window and before its end: a run that ends exactly at the end of a window belongs to the next. When the version stops being watched, the window that has not ended is not analysed; when it is watched again, a new watch begins with a new first window.

**H-DRIFT-5. The score of a window.** For a window that has at least `minRuns` sampled runs, 1 when the drift gate does not give it, and whose watch has a release baseline, the host MUST score every sampled run of the window (H-DRIFT-12) by every drift metric as a record of the drift suite: the identifier of the run as `id`, its input as `input` and no `expected`; its observation built from its history by [H-EVAL-2](evaluation.md#running-a-suite); the skill of the metric called by [H-EVAL-3](evaluation.md#metrics) and its answer read by [H-EVAL-4](evaluation.md#metrics) and [H-EVAL-5](evaluation.md#metrics), so that a failed call or an answer that is not valid scores 0. The **score of a drift metric over the window** is the aggregate of the scores of its sampled runs by the metric's `aggregate` ([H-EVAL-7](evaluation.md#scores)). The other metrics of the suite are not called, and its thresholds, budgets and baseline take no part.

## Drift and its threshold

**H-DRIFT-6. Drift and its threshold.** The **drift** of a drift metric is its release baseline less its score, when that is greater than 0, and 0 otherwise: how far the metric fell, never how far it rose. Its score is, for the source `sampling`, its score over the window (H-DRIFT-5), and for the source `evaluation`, its score in the scheduled re-evaluation of the window (H-DRIFT-13). A drift metric **breaches** when its drift is greater than the `maxDrift` of the drift gate as the policy gives it when the window begins: a metric that falls by exactly `maxDrift` does not breach, as a score exactly at its threshold passes ([H-EVAL-8](evaluation.md#scores)) and a metric that falls by exactly `maxRegression` does not regress ([H-EVAL-12](evaluation.md#baseline)). Every value is exact and every comparison is made as [H-EVAL-6](evaluation.md#scores) says. The drift that a result of the drift gate holds for each metric ([H-GATE-1](lifecycle.md#gate-results)) is the drift of the source `sampling`, over the sampled live runs that ended within `window` before the gate ran, against the latest passing evaluation of the version as [The gates](../../docs/manifests/policy.md#the-gates) says.

## Distribution measures

The **distribution measures** compare the runs of a window with the distribution baseline of its watch. Each measure has a **distance**, an exact value from 0 to 1, and its threshold is the value the drift gate's `distribution` gives for it. Where *B* is the set of runs of the baseline and *W* the set of runs of the window, the **share** of *B* that has a property is the number of the runs of *B* that have it divided by the number of the runs of *B*, and likewise for *W*. A run is **overridden** when its history has an event `agent.approval-denied` ([Events](../events.md)): a person refused a call that the version asked to make.

**H-DRIFT-15. Distribution measures.** A host MUST compute the distance of each measure that the drift gate's `distribution` names, exactly as [H-EVAL-6](evaluation.md#scores) computes, as follows:

| Measure | Distance |
| --- | --- |
| `branches` | For every step identifier that the `path` of the observation of a run of *B* or of *W* holds, the share of *B* whose path holds it less the share of *W* whose path holds it, without its sign; the distance is the greatest of these, and 0 when no path holds a step, as for an agent. |
| `toolCalls` | The same, for the `skill` of each entry of the `toolCalls` of the observation, the name of the skill called: for every name that a run of *B* or of *W* called, the share of *B* that called it less the share of *W* that called it, without its sign; the greatest of these, and 0 when no run called a tool. |
| `tokens` | Where *t* of a run is the `input` and the `output` of the `tokens` of its observation added up, *b* the mean of *t* over *B* and *w* the mean of *t* over *W*: *b* less *w*, without its sign, divided by the greater of *b* and *w*; 0 when both are 0. |
| `overrides` | The share of *B* that was overridden less the share of *W* that was overridden, without its sign. |
| `inputs` | For each member name *n* that `inputs` lists, its own measure: the value of a run is the member *n* of its input, two values being the same when their [canonical JSON](../../docs/versioning.md#canonical-json) is the same, and a run whose input has no member *n* has the value *absent*; the distance is the total variation distance of the two distributions, half the sum, over every value that a run of *B* or of *W* has, of the share of *B* with that value less the share of *W* with it, without its sign. |

A measure **breaches** when its distance is greater than its threshold: a distance of exactly its threshold does not breach. The baseline window, compared with itself, has the distance 0 for every measure.

Every distance is a **total variation distance**, the share of the runs that would have to change to make one distribution the other, except that of `tokens`. For `branches`, `toolCalls` and `overrides`, it is the total variation distance of a property a run has or has not — whether its path holds a step, whether it called a skill, whether it was overridden — which is the difference of the two shares, and the measure takes the step or the skill whose share moved most. Each run counts once, however often it visited a step or called a skill, so a loop does not weigh more than a branch; and a property no run has is defined and gives 0. For `tokens`, the change of the mean relative to the greater mean lies from 0 to 1, so that one threshold means the same at a hundred tokens a run as at a hundred thousand, and is defined when the version used none; the mean, and not a percentile, is compared because the tokens of the runs add up to what they cost. A total variation distance needs no logarithm and stays finite when a value occurs in only one of the two sets, as the population stability index and the Kullback–Leibler divergence do not, so every distance is an exact rational number and its comparison with a threshold has no tolerance.

## The verdicts of a window

**H-DRIFT-7. The verdicts of a window.** The analysis of a window decides one verdict for each source of the drift gate, and the host MUST decide them so:

- for `sampling`: `insufficient` when the window has fewer than `minRuns` sampled runs, or its watch has no release baseline: nothing is scored and nothing is compared; otherwise `breached` when at least one drift metric breaches over its sampled runs (H-DRIFT-6); otherwise `held`;
- for `evaluation`: `insufficient` when the watch has no release baseline, or the scheduled re-evaluation of the window is without scores; otherwise `breached` when at least one drift metric breaches in the re-evaluation (H-DRIFT-6); otherwise `held`;
- for `distribution`: `insufficient` when the window has fewer than `minRuns` live runs, or ends before the baseline window does; otherwise `breached` when at least one measure breaches (H-DRIFT-15); otherwise `held`.

**H-DRIFT-8. A gap.** A **gap** is a time in which no live run of a watched version ends. A host MUST NOT fill a gap: the runs of a window count in that window and in no other, a score or a share is never carried over from an earlier window nor estimated, and a window that a gap leaves `insufficient` for a source MUST NOT be taken as `breached` or as `held` for it. Each source stays as the latest window that was not `insufficient` for it left it: a gap neither starts a breach nor ends one.

## The event

**H-DRIFT-9. The event.** At the end of a window whose verdict for a source is `breached`, the host MUST record an event `drift.breached` for that source when the latest earlier window of the same watch whose verdict for that source was not `insufficient` was `held`, or when there is no such window; and MUST NOT record one at any other time. A source that breaches in window after window therefore has one event, and a second only after a window that held for it, however many `insufficient` windows lie between them; two sources that breach in the same window record an event each, `evaluation` first, then `sampling`, then `distribution`.

**H-DRIFT-10. The payload.** An event `drift.breached` MUST be valid against [`host-event.schema.json`](../../schemas/semantics/host-event.schema.json), and holds:

| Member | Content |
| --- | --- |
| `type` | `drift.breached`. |
| `source` | The source that breached: `evaluation`, `sampling` or `distribution`. |
| `time` | When the host recorded the event, at or after the end of the window. |
| `environment` | The environment. |
| `target` | The kind and the name of the process or the agent, the version and its digest. |
| `suite` | The name and the digest of the drift suite. |
| `policy` | The name of the policy whose drift gate applied. |
| `window` | The `start` and the `end` of the window. |
| `runs` | For `sampling` the number of the sampled runs of the window; for `evaluation` the number of the runs of the scheduled re-evaluation, one for each record of the dataset; for `distribution` the number of the live runs of the window. |
| `maxDrift` | For `evaluation` and `sampling`: the `maxDrift` of H-DRIFT-6, as an exact score. |
| `metrics` | For `evaluation` and `sampling`: for every drift metric, its `score` over the window (H-DRIFT-5) or in the re-evaluation (H-DRIFT-13), its `baseline` (H-DRIFT-2) and its `drift` (H-DRIFT-6), each an exact score, and whether it `breached`. |
| `baseline` | For `distribution`: the `start`, the `end` and the number of `runs` of the baseline window (H-DRIFT-14). |
| `measures` | For `distribution`: every measure the drift gate names — `branches`, `toolCalls`, `tokens`, `overrides`, and in `inputs` one for each member it lists — with its `distance` and its threshold `maxShift`, each an exact score, and whether it `breached` (H-DRIFT-15). |

The host MUST keep every event `drift.breached` it records with the digest of the version, and MUST NOT change it afterwards. A `state` trigger that names `drift-breached` fires for it ([H-TRIG-40](triggers.md#state)).

**H-DRIFT-11. A breach acts only through triggers.** Recording a `drift.breached` MUST NOT move, set or remove a pointer of a channel, change the lifecycle state of the version, or be a result of a gate. A process reacts to a breach only through a `state` trigger that watches it, and what it does — a rollback, an abort of a canary, a message to a person — is a request it makes like any other. A `state` trigger names a process and fires only for the breaches of the versions of that process ([H-TRIG-40](triggers.md#state)), so a breach of a version of an agent is recorded and kept like any other, but no trigger fires for it and nothing reacts to it; whether a `state` trigger should name an agent is an unresolved question of [RFC 0013](../../rfcs/0013-drift-breach.md#unresolved-questions).

## Test vectors of sampling

The table gives, for seven identifiers, the ninth to sixteenth bytes of the hash in hexadecimal, the integer they are read as, the sampling bucket, and whether each run is sampled at three values of `sample`. A sampling bucket exactly at `sample` times 10 000, such as 5000 at 0.5, is not less than it, and the run is not sampled. The tests of the tools of this repository compute the table again from the identifiers.

<!-- sampling-vectors -->
| Run | Bytes 9 to 16 | Integer | Sampling bucket | 0.25 | 0.5 | 1 |
| --- | --- | --- | --- | --- | --- | --- |
| `run-017712` | `a70c04e40244efa0` | 12037001281391620000 | 0 | yes | yes | yes |
| `run-001403` | `19137f2c7c3c0e21` | 1806927704545300001 | 1 | yes | yes | yes |
| `run-008692` | `e4d70386c41f3b03` | 16489652437991242499 | 2499 | yes | yes | yes |
| `run-000418` | `8abab5c039091704` | 9996502160097482500 | 2500 | no | yes | yes |
| `run-002217` | `e1605eaefa28c567` | 16240084361912304999 | 4999 | no | yes | yes |
| `run-000147` | `333f323f4ba60138` | 3692725466900595000 | 5000 | no | no | yes |
| `run-003706` | `c102c04c12155b6f` | 13907890032226949999 | 9999 | no | no | yes |

## Rules no case shows

An [`eval` case](../../conformance/README.md#eval) with a timeline gives the passing or failing score record of the version, when its watch began, the live runs that ended with the time of each, what was observed of each, and the answer of every drift metric for each sampled run, and, with `reevaluate`, the runs and answers of every scheduled re-evaluation; it expects the events `drift.breached` the host records up to a time it gives. The rules below are about what lies outside that, and are listed with the reason; every other rule of this chapter is cited by an eval case.

<!-- engine-tested -->
| Rule | Why no case shows it |
| --- | --- |
| `H-DRIFT-3` | A case gives the live runs of the version as its timeline; which of the runs a host holds are live runs is shown by no case. |
| `H-DRIFT-11` | A case expects the events a host records; that recording one moves no pointer, changes no state and gives no gate result is shown by no case. |
