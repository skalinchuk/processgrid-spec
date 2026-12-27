# RFC 0013: The drift-breach event

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-25
- Decided: 2026-12-27
- Supersedes: —
- Superseded by: —

## Summary

A host watches every version that a channel of an environment points to, as its version or its canary version, when the policy of the environment has a `drift` gate. In windows of the gate's `window`, three sources feed one timeline of the version. **Online sampling**: the gate's metrics score a fraction `sample` of its live runs, chosen by a bucket of the identifier of each run, and each score is compared with the version's **release baseline**, its score in the latest passing evaluation kept before the watch began. A **scheduled re-evaluation**, with `reevaluate`: at the end of every window the suite runs again for the version on its dataset, and its scores are compared with the same baseline. **Distribution measures**, with `distribution`: how the live runs of a window spread over steps, tool calls, token usage, human overrides and values of named input members, against the live runs of the first window of the watch, the baseline captured at release. A metric whose score falls more than `maxDrift` below its baseline breaches, and a measure whose distance is greater than its threshold; a value exactly at its threshold does not. When a window breaches for a source after a window that held for it, or as the first window that decides for it, the host records the event `drift.breached`, naming the source, which a `state` trigger can watch so that a process reacts. A window with too few runs — a gap — decides nothing. A new chapter of the host, [`semantics/host/drift.md`](../semantics/host/drift.md), states this as rules `H-DRIFT-1` to `H-DRIFT-15`; a new schema, [`host-event.schema.json`](../schemas/semantics/host-event.schema.json), defines the event; the `state` trigger gains the event `drift-breached` and the rule `H-TRIG-40`; and the `eval` case type gains the smallest extension that lets a case give a timeline of live runs and expect the events.

## Motivation

A `drift` gate measures, when it runs, how far the runs of a version in an environment score below the version's evaluation, and a policy passes or fails it. Nothing says when it runs, and nothing happens between two runs of it: a version on `stable` whose model provider changes under it, or whose inputs move away from its dataset, keeps running until someone looks. The specification has no way for a process to react, and two hosts that watched for drift on their own would compare different runs, decide differently at the edge of `maxDrift`, and either fire on every gap in the traffic or never fire after one.

Drift has more than one face. A model provider that changes a model under a dated name shows on the golden dataset, without any change in the traffic; a change in the traffic shows in the live runs, and when nobody judges them all, in a sample of them; and a version can drift while every judged score stays where it was — people begin to refuse its calls, it takes other branches, it uses more tokens, or its inputs move to values its dataset never had. A contract that watched only the judged scores of the live runs would miss two of these.

For example, `ph-reader` 1.1.0 passed its evaluation with `reading-plausible` 0.9. In production its readings begin to score 0.84 on a day. The laboratory wants a review process started once when that happens, not once an hour while it lasts, and not when a night without samples leaves a window with a single bad reading.

## Proposal

### Schemas

- `schemas/semantics/host-event.schema.json`: the event `drift.breached`, recorded outside the history of any run, a union discriminated by its `source`, `evaluation`, `sampling` or `distribution`, each with `type`, `time`, `environment`, `target` (kind, name, version and digest), `suite` (name and digest), `policy`, `window` (`start` and `end`) and `runs`; for `evaluation` and `sampling`, `maxDrift` and, for every drift metric, its `score`, `baseline` and `drift` as exact scores and whether it `breached`; for `distribution`, the `baseline` window with its `start`, `end` and `runs`, and `measures`, the `distance` and the threshold `maxShift` of every measure as exact scores and whether it `breached`.
- `schemas/policy.schema.json`: the drift gate gains three optional members: `sample`, greater than 0 and at most 1, by default 1; `reevaluate`, by default false; and `distribution`, the thresholds, from 0 to 1, of the measures `branches`, `toolCalls`, `tokens`, `overrides` and, by member of the input, `inputs`. A gate without them keeps its meaning: every live run is sampled, and the other two sources are off.
- `conformance/case.schema.json`: the result of the drift gate in `given.registry.gateResults` of an http case gives the drift of each metric as an exact score, the drift of `H-DRIFT-6`, rather than a JSON number, which cannot hold a baseline less a mean of one third.
- `schemas/triggers/state.schema.json`: the event `drift-breached` in `events`. Its context has `event` and `drift`, the event as recorded, and none of `run`, `step` and `state`.

### Semantics

The rules are in [`semantics/host/drift.md`](../semantics/host/drift.md):

- **What is compared** (`H-DRIFT-1` to `H-DRIFT-3`). A host with a drift gate in the policy of an environment watches the version and the canary version of every channel that the drift suite targets; a shadow version is not watched. A watch begins at the release of the version to the environment. The release baseline is the score of each drift metric in the latest passing score record of the version by the drift suite in the environment kept before the watch began, captured then and kept for the whole watch: no later run of the suite, passing or failing, changes it, which settles which evaluation is the reference without telling a scheduled one from the others. The live runs are the completed and failed runs of the version in the environment, other than shadow runs and the runs of a suite's records.
- **The sources** (`H-DRIFT-12` to `H-DRIFT-14`). A live run is sampled when its **sampling bucket** — the ninth to sixteenth bytes of the SHA-256 hash of its identifier, as an unsigned integer modulo 10 000 — is less than `sample` times 10 000; only sampled runs are scored, and a run exactly at the boundary is not sampled. The bytes are not those of the bucket of a canary, so that a sample does not follow the assignment to a canary. With `reevaluate`, the host starts a **scheduled re-evaluation** at the end of every window — the drift suite run for the version on its dataset, with the drift metrics only — which is the one kind of run of the suite that is scheduled; its scores are kept with the window and never become a baseline or a gate result, and a run of a record that does not end leaves it without scores. The **distribution baseline** is the live runs of the first window of the watch with at least `minRuns` of them, sampled or not, captured when it ends and kept for the watch: the traffic of the version right after its release, not the dataset, whose records are chosen to cover cases rather than to occur as often as in the environment.
- **Windows** (`H-DRIFT-4`, `H-DRIFT-5`). Windows of the gate's `window` follow one another from the time the version became watched, as the windows of a canary do; each is analysed when it ends. A run belongs to the window in which it ended, a run at the end of one to the next. A window with at least `minRuns` sampled runs scores every sampled run by every drift metric as a record without `expected`, reading each answer by `H-EVAL-4`, and aggregates each metric as the suite says.
- **Distribution measures** (`H-DRIFT-15`). Every distance is an exact value from 0 to 1. `branches` and `toolCalls` take, over every step of a path or skill called, the difference of the shares of baseline and window runs that have it, and keep the greatest; `overrides` is the difference of the shares of runs with an `agent.approval-denied`; `inputs` is, for each named member, the total variation distance of its values, a run without the member having the value *absent*; `tokens` is the change of the mean token usage of a run, divided by the greater of the two means. A total variation distance, of which the first three are the case of a property a run has or has not, is the share of runs that would have to change, needs no logarithm and stays finite for a value seen on one side only, unlike the population stability index or the Kullback–Leibler divergence, so it is exact and compared without tolerance; counting each run once keeps a loop from outweighing a branch; and the relative change of the mean token usage lets one threshold serve at any scale.
- **Drift and its threshold** (`H-DRIFT-6` to `H-DRIFT-8`). The drift of a metric is its baseline less its score — over the sampled runs, or in the re-evaluation — when that is positive, and 0 otherwise. It breaches when it is greater than `maxDrift`: exactly `maxDrift` does not breach, consistently with `H-EVAL-8` and `H-EVAL-12`. A window has a verdict for each source: `insufficient` with too few sampled runs, too few live runs or before the baseline window, without a release baseline or a re-evaluation without scores; `breached` when a metric or a measure breaches; and `held` otherwise. A gap is not filled: runs are never carried from one window to another, and an `insufficient` window neither starts nor ends a breach of its source. The drift that a result of the drift gate holds is the drift of sampling, over the sampled runs within `window` before the gate runs.
- **The event** (`H-DRIFT-9` to `H-DRIFT-11`). A window `breached` for a source records `drift.breached` for it when the latest earlier window that decided for that source held, or none did: one event for a breach however long it lasts, and another only after a window held; two sources that breach in one window record an event each, `evaluation`, `sampling`, `distribution` in that order. The event is kept and never changed. It moves no pointer, changes no lifecycle state and is no gate result: a process reacts to it through a `state` trigger (`H-TRIG-40`), and what it does is a request like any other.

### Conformance

The `eval` case type gains `given.timeline` and `expect.breaches`. A run of a timeline gives, besides its identifier and the time it ended, its `input`, its `observation`, whether it was `overridden`, and, when it is sampled, the `answers` of the drift metrics; with `reevaluate`, `reevaluations` gives the runs and answers of the scheduled re-evaluation of every window. An expected event names its `source`.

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
    - source: sampling
      window: {start: "2026-03-03T00:00:00Z", end: "2026-03-04T00:00:00Z"}
      runs: 2
      metrics:
        reading-plausible: {score: "0.84", baseline: "0.9", drift: "0.06", breached: true}
```

The run of the suite the case already describes is the latest evaluation of the version, and its score record, when it passes, is the release baseline: the case needs no second way to give a baseline. Each run of the timeline gives the time it ended and the answer of every drift metric, the output the skill returned or the typed failure of its call, which a runner gives the host as the answer of the call; the score is read from it by `H-EVAL-4`, so that a judge whose output requires an explanation beside its score appears as it answers, and a failed call or an output that is not valid scores 0. A timeline that gave scores alone would make the runner invent an output `{"score": s}`, which the output type of such a judge rejects, and could not show a failed call. `pgspec evals` checks that the policy of the environment has a drift gate on the suite, that the version is watched, that a sampled run gives an answer of every drift metric and a run that is not sampled none, that the runs give what the distribution measures read, and that a re-evaluation is given for each window exactly when the gate re-evaluates, and computes the windows, their verdicts and the events with exact arithmetic. No time of a timeline and no bound of an expected window is within a leap second: a case gives no table of leap seconds, so the windows around one are not fixed by the case, and the checker reports such a time. Twelve cases cover a timeline that holds, a fall of exactly `maxDrift`, a fall just beyond it, a breach that lasts, a breach ended by a window that held, a gap within a breach, too few runs, a run at the end of a window, a window that has not ended, a version without a passing evaluation, a watched canary version, and two metrics with their own aggregates; two more show a judge whose answer requires an explanation, and a failed call and an answer without its required member, each scoring 0; and four the sources: runs outside a sample ignored with a run exactly at the boundary, a scheduled re-evaluation that breaches beside sampling in the same window, a shift of human overrides at a constant score that breaches while the token usage moves by exactly its threshold and holds, and a shift of an input member exactly at its threshold that holds and then beyond it.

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

A drift gate without `sample`, `reevaluate` and `distribution` scores every live run and nothing else, as before. A runner of the conformance suite must change: an eval case can give `given.timeline` and `expect.breaches`, for which it gives the host the live runs, answers the drift metrics, lets the clock reach `until` and compares the events. An engine with a host must watch versions, record the event and fire `state` triggers for it.

## Alternatives

- **Sliding windows**, a window ending at every run. They make the number and the timing of events depend on the traffic, and a case would need the instant of every analysis. Tumbling windows from the start of the watch are what the canary analysis already does.
- **An event for every breached window.** It repeats the same news while a breach lasts and starts a process each time. The event marks the start of a breach, as a `condition` trigger fires on the edge and not on the level.
- **A gap as a breach, or as an end of one.** A night without samples would then start a review, or a breach would be forgotten because the traffic paused. A window without enough runs decides nothing.
- **Carrying runs over a gap**, so that a window always has `minRuns`. The score would then mix runs from different times, and a recent fall would be diluted by old runs.
- **Sampling at random, or by the bucket of a canary.** A random sample makes two hosts score different runs and decide differently; the sample is fixed by the identifier of each run instead. The bucket of a canary would tie the sample to the assignment, so that a sample smaller than a canary takes only runs of the canary version; the sampling bucket reads other bytes of the same hash.
- **Scoring every live run, with no sample.** A model-judged drift metric on every run can cost as much as the runs themselves. `sample` lets a policy bound that cost, by default 1, every run.
- **A release baseline that a later passing evaluation replaces.** Every run of the suite would then have to be told apart as scheduled or not, and a pass of a re-evaluation would hide the drift it measured. The baseline is captured when the watch begins and kept for it; a scheduled re-evaluation is compared with it.
- **The dataset as the distribution baseline.** The records of a golden dataset are chosen to cover cases, not to occur as often as they do in the environment, so the traffic of any version would seem to drift from them. The first window of the watch with enough runs is the baseline instead.
- **The population stability index or the Kullback–Leibler divergence** for the distribution measures. Both need logarithms, which are not exact, and are infinite for a value seen on one side only, which needs a smoothing that two hosts would choose differently.
- **The release baseline as the evaluation that verified the version.** The policy already compares the drift gate with the latest passing evaluation; a re-evaluation that passes is the better reference, and one that fails is the evaluation gate's to report.
- **A breach that rolls back on its own.** A rollback or an abort is a move with its own checks. The event leaves the decision to a process that watches it.
- **The event in the history of a run.** A breach is about a version over many runs, not about one run, so it has its own schema outside every history.

## Security and privacy

A drift metric scores live runs from their histories, with their inputs and outputs: the environment must keep payloads in full, as `PGV106` already requires of a drift gate, and a model-judged drift metric sends live data to the judge's model provider — the sampled runs only, so that `sample` also bounds how much of it leaves the environment. A distribution baseline keeps the inputs and observations of the runs of one window for as long as the watch lasts. A scheduled re-evaluation runs the version on the dataset, as an evaluation does. The event holds scores, distances, names, versions and digests, and no payload of a run: a measure of `inputs` names a member, not its values.

## Unresolved questions

- **Agents in `state` triggers.** A `state` trigger names a process, so a breach of an agent's version cannot be watched yet: the host records and keeps it, but no trigger fires for it and nothing reacts to it, as `H-DRIFT-11` says. Whether `state` should name an agent as well is open.
- **Reading events through the control API.** No operation lists the events `drift.breached` a host keeps. Whether the control API should, is open.
- **A schedule of its own for re-evaluation.** A scheduled re-evaluation runs at the end of every window; whether it should have a period of its own, longer than the window, is open.
- **Numeric members of an input.** The measure `inputs` compares values as categories, which suits a member with few values; whether a numeric member should be compared by its mean or its quantiles instead is open.
- **Outputs.** The distribution of the outputs of the runs, other than through the metrics, is not measured; whether it should be is open.

## Decision

—
