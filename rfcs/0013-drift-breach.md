# RFC 0013: The drift-breach event

- Status: proposed
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-25
- Decided: —
- Supersedes: —
- Superseded by: —

## Summary

A host watches every version that a channel of an environment points to, as its version or its canary version, when the policy of the environment has a `drift` gate. In windows of the gate's `window`, it scores the live runs of the version by the gate's metrics and compares each score with the version's **release baseline**, its score in the latest passing evaluation. A metric whose score falls more than `maxDrift` below its baseline breaches; a fall of exactly `maxDrift` does not. When a window breaches after a window that held, or as the first window that decides, the host records the event `drift.breached`, which a `state` trigger can watch so that a process reacts. A window with fewer than `minRuns` runs — a gap — decides nothing. A new chapter of the host, [`semantics/host/drift.md`](../semantics/host/drift.md), states this as rules `H-DRIFT-1` to `H-DRIFT-11`; a new schema, [`host-event.schema.json`](../schemas/semantics/host-event.schema.json), defines the event; the `state` trigger gains the event `drift-breached` and the rule `H-TRIG-40`; and the `eval` case type gains the smallest extension that lets a case give a timeline of live runs and expect the events.

## Motivation

A `drift` gate measures, when it runs, how far the runs of a version in an environment score below the version's evaluation, and a policy passes or fails it. Nothing says when it runs, and nothing happens between two runs of it: a version on `stable` whose model provider changes under it, or whose inputs move away from its dataset, keeps running until someone looks. The specification has no way for a process to react, and two hosts that watched for drift on their own would compare different runs, decide differently at the edge of `maxDrift`, and either fire on every gap in the traffic or never fire after one.

For example, `ph-reader` 1.1.0 passed its evaluation with `reading-plausible` 0.9. In production its readings begin to score 0.84 on a day. The laboratory wants a review process started once when that happens, not once an hour while it lasts, and not when a night without samples leaves a window with a single bad reading.

## Proposal

### Schemas

- `schemas/semantics/host-event.schema.json`: the event `drift.breached`, recorded outside the history of any run, with `type`, `time`, `environment`, `target` (kind, name, version and digest), `suite` (name and digest), `policy`, `window` (`start` and `end`), `runs`, `maxDrift` and, for every drift metric, its `score`, `baseline` and `drift` as exact scores and whether it `breached`. While it is the one host event, the schema is that event; a second event will make the root a discriminated union, which widens it.
- `conformance/case.schema.json`: the result of the drift gate in `given.registry.gateResults` of an http case gives the drift of each metric as an exact score, the drift of `H-DRIFT-6`, rather than a JSON number, which cannot hold a baseline less a mean of one third.
- `schemas/triggers/state.schema.json`: the event `drift-breached` in `events`. Its context has `event` and `drift`, the event as recorded, and none of `run`, `step` and `state`.

### Semantics

The rules are in [`semantics/host/drift.md`](../semantics/host/drift.md):

- **What is compared** (`H-DRIFT-1` to `H-DRIFT-3`). A host with a drift gate in the policy of an environment watches the version and the canary version of every channel that the drift suite targets; a shadow version is not watched. The release baseline is the score of each drift metric in the latest passing score record of the version by the drift suite in the environment; a scheduled re-evaluation that passes replaces it for the windows that begin afterwards, one that fails leaves it, and its failure is the evaluation gate's concern. The live runs are the completed and failed runs of the version in the environment, other than shadow runs and the runs of a suite's records, and every one of a window is scored: no sample. A measure of the distribution of inputs or outputs that no metric scores is not drift, and records no event.
- **Windows** (`H-DRIFT-4`, `H-DRIFT-5`). Windows of the gate's `window` follow one another from the time the version became watched, as the windows of a canary do; each is analysed when it ends. A run belongs to the window in which it ended, a run at the end of one to the next. A window with at least `minRuns` runs scores every run by every drift metric as a record without `expected`, and aggregates each metric as the suite says.
- **Drift and its threshold** (`H-DRIFT-6` to `H-DRIFT-8`). The drift of a metric is its baseline less its score when that is positive, and 0 otherwise. It breaches when it is greater than `maxDrift`: exactly `maxDrift` does not breach, consistently with `H-EVAL-8` and `H-EVAL-12`. A window is `insufficient` with fewer than `minRuns` runs or without a baseline, `breached` when a metric breaches, and `held` otherwise. A gap is not filled: runs are never carried from one window to another, and an `insufficient` window neither starts nor ends a breach. The drift that a result of the drift gate holds is this drift, over the runs within `window` before the gate runs.
- **The event** (`H-DRIFT-9` to `H-DRIFT-11`). A `breached` window records `drift.breached` when the latest earlier window that decided held, or none did: one event for a breach however long it lasts, and another only after a window held. The event is kept and never changed. It moves no pointer, changes no lifecycle state and is no gate result: a process reacts to it through a `state` trigger (`H-TRIG-40`), and what it does is a request like any other.

### Conformance

The `eval` case type gains `given.timeline` and `expect.breaches`:

```yaml
given:
  # the suite, the version, its dataset, observations and answers: the latest evaluation
  timeline:
    from: "2026-03-02T00:00:00Z"
    until: "2026-03-05T00:00:00Z"
    runs:
      - run: run-0001
        at: "2026-03-03T03:00:00Z"
        answers:
          reading-plausible:
            output: {score: 0.9}
expect:
  passed: true
  metrics: {…}
  breaches:
    - window: {start: "2026-03-03T00:00:00Z", end: "2026-03-04T00:00:00Z"}
      runs: 2
      metrics:
        reading-plausible: {score: "0.84", baseline: "0.9", drift: "0.06", breached: true}
```

The run of the suite the case already describes is the latest evaluation of the version, and its score record, when it passes, is the release baseline: the case needs no second way to give a baseline. Each run of the timeline gives the time it ended and the answer of every drift metric, the output the skill returned or the typed failure of its call, which a runner gives the host as the answer of the call; the score is read from it by `H-EVAL-4`, so that a judge whose output requires an explanation beside its score appears as it answers, and a failed call or an output that is not valid scores 0. A timeline that gave scores alone would make the runner invent an output `{"score": s}`, which the output type of such a judge rejects, and could not show a failed call. `pgspec evals` checks that the policy of the environment has a drift gate on the suite, that the version is watched, and that every run gives an answer of every drift metric, and computes the windows, their verdicts and the events with exact arithmetic. No time of a timeline and no bound of an expected window is within a leap second: a case gives no table of leap seconds, so the windows around one are not fixed by the case, and the checker reports such a time. Twelve cases cover a timeline that holds, a fall of exactly `maxDrift`, a fall just beyond it, a breach that lasts, a breach ended by a window that held, a gap within a breach, too few runs, a run at the end of a window, a window that has not ended, a version without a passing evaluation, a watched canary version, and two metrics with their own aggregates; two more show a judge whose answer requires an explanation, and a failed call and an answer without its required member, each scoring 0.

### Examples

A trigger that starts a review when a version of `sample-intake` drifts in `prod`:

```yaml
type: state
target:
  process: drift-review
  channel: stable
process: sample-intake
events:
  - drift-breached
filter: ${ trigger.drift.environment == 'prod' }
input:
  version: ${ trigger.drift.target.version }
  windowEnd: ${ trigger.drift.window.end }
```

An event whose `drift` is the number `0.1` instead of the exact score `"0.1"` is `PGS002` at `/metrics/reading-plausible/drift`.

## Compatibility

A manifest that is valid today stays valid and keeps its meaning. A policy with a drift gate now also makes the host watch the versions of the environment, which changes no command of any run and moves no pointer. A host records events it did not record before, and a `state` trigger fires only for the events it names, so no existing trigger fires more often.

A runner of the conformance suite must change: an eval case can give `given.timeline` and `expect.breaches`, for which it gives the host the live runs, answers the drift metrics, lets the clock reach `until` and compares the events. An engine with a host must watch versions, record the event and fire `state` triggers for it.

## Alternatives

- **Sliding windows**, a window ending at every run. They make the number and the timing of events depend on the traffic, and a case would need the instant of every analysis. Tumbling windows from the start of the watch are what the canary analysis already does.
- **An event for every breached window.** It repeats the same news while a breach lasts and starts a process each time. The event marks the start of a breach, as a `condition` trigger fires on the edge and not on the level.
- **A gap as a breach, or as an end of one.** A night without samples would then start a review, or a breach would be forgotten because the traffic paused. A window without enough runs decides nothing.
- **Carrying runs over a gap**, so that a window always has `minRuns`. The score would then mix runs from different times, and a recent fall would be diluted by old runs.
- **Sampling live runs.** A sample makes two hosts score different runs and decide differently. Every live run of a window is scored; the cost of a model-judged drift metric is the open question below.
- **The release baseline as the evaluation that verified the version.** The policy already compares the drift gate with the latest passing evaluation; a re-evaluation that passes is the better reference, and one that fails is the evaluation gate's to report.
- **A breach that rolls back on its own.** A rollback or an abort is a move with its own checks. The event leaves the decision to a process that watches it.
- **The event in the history of a run.** A breach is about a version over many runs, not about one run, so it has its own schema outside every history.

## Security and privacy

A drift metric scores live runs from their histories, with their inputs and outputs: the environment must keep payloads in full, as `PGV106` already requires of a drift gate, and a model-judged drift metric sends live data to the judge's model provider. The event holds scores, names, versions and digests, and no payload of a run.

## Unresolved questions

- **Agents in `state` triggers.** A `state` trigger names a process, so a breach of an agent's version cannot be watched yet: the host records and keeps it, but no trigger fires for it and nothing reacts to it, as `H-DRIFT-11` says. Whether `state` should name an agent as well is open.
- **Sampling for costly metrics.** Scoring every live run by a model-judged metric can be expensive. Whether a drift gate should give a sampling rate, fixed by the identifier of a run as the assignment to a canary is, is left to a later RFC.
- **Reading events through the control API.** No operation lists the events `drift.breached` a host keeps. Whether the control API should, is open.
- **Distribution measures.** Measures of how inputs or outputs are distributed, such as a population stability index, are not drift in the sense of this RFC. Whether a policy should give a threshold for one is open.

## Decision

—
