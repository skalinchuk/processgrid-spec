# RFC 0012: Percentage canaries and shadow runs

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-25
- Decided: 2026-12-27
- Supersedes: —
- Superseded by: —

## Summary

A channel of an environment can carry, beside the version it points to, a **canary** — a second version with a percentage of the runs started through the channel — and a **shadow** — a third version that runs beside every run of the channel on the same input, with every effect other than reading and calling a model suppressed. Which runs go to the canary depends on the identifier of the run alone, by a fixed hash, so that every host assigns the same run to the same version. A policy can analyse the canary in windows, from the score records of its suites and the error rate of its runs, and promote it to the version of the channel or remove it, with the verdict at each threshold stated exactly. A new chapter of the host, [`semantics/host/rollouts.md`](../semantics/host/rollouts.md), states this as rules `H-ROLL-1` to `H-ROLL-13`. The `Environment` and `Policy` schemas, the control API and the event `run.started` gain the members it needs, a new core error type `effect-suppressed` records what a shadow run did not do, and the http and eval case types gain the smallest extensions that let cases show assignment and verdicts.

## Motivation

Today a channel points to one version, and moving it moves every run at once. An author who wants to try a new version of a process on a small share of real traffic can only define a second channel, such as `canary`, and make some callers use it: the callers then decide the share, and nothing compares the two versions or rolls the new one back. An author who wants to see how a candidate behaves on live inputs before any caller sees its results has no way to run it without its effects reaching the world.

For example, `sample-intake` 1.5.0 changes how an agent classifies a sample. The laboratory wants 5 % of the intake runs in production to use 1.5.0, to promote it automatically when its classification scores hold up and few of its runs fail, and to remove it at once when they do not; and it wants 1.6.0-rc.1 to see every intake in the meantime without sending a message or writing a record. None of this can be written today, and two hosts that implemented it on their own would send different runs to the canary and decide differently at the edge of a threshold.

## Proposal

### Schemas and profiles

- `schemas/common/canary.schema.json`: a closed object with `version`, an exact version, and `percentage`, a number from 0 to 100 that is a multiple of 0.01. Both are required.
- `Environment`: a channel pointer is either a version, as before, or a closed object with `version` (required), `canary` and `shadow`, a version. A pointer that is a version alone is the object with that `version` and nothing else.
- `Policy`: an optional `canary` member beside `gates`: `suites` (required, suite names), `window` (required, a duration), `minRuns` (an integer of at least 1, by default 1) and `maxErrorRate` (required, a rate from 0 to 1).
- The event `run.started` gains an optional `shadow` with the `runId` of the live run.
- The control API: `Channel` and `MoveRequest` gain optional `canary` and `shadow`. A move gives the channel exactly the canary and the shadow of its request.
- The static rules: `PGV063` and `PGV064` apply to the canary version and the shadow version as to the version; `PGV085` to the `window` of a canary analysis.

### Semantics

The rules are in [`semantics/host/rollouts.md`](../semantics/host/rollouts.md):

- **Moves** (`H-ROLL-1`, `H-ROLL-2`). The canary and the shadow are set and removed only by moves, and a canary version or shadow version that a move gives is checked by the conditions of `H-GATE-3`, at `/body/canary/version`, `/body/shadow` or the place in the manifest. A canary of more than 0 % and less than 100 %, and a shadow, are **admitted** with every gate of the policy but `drift`: the drift gate reads the live runs of the version in the environment, which a version has only once a canary of it took some, so requiring it at admission would keep every new version out of an environment whose policy has one. The drift gate is checked, with the others, for every move that makes a version the version of a channel — a move of the pointer, a rollback, an apply or a promotion — and for a canary at 0 % or 100 %, including a change of only the percentage to 100; it then reads the runs the canary had. A rollback removes both. A version that is the canary or the shadow of a channel cannot be retired; everywhere else, the version a channel points to is its version.
- **Assignment** (`H-ROLL-3`, `H-ROLL-4`). The bucket of a run is the first eight bytes of the SHA-256 hash of its identifier in UTF-8, read as an unsigned big-endian integer, modulo 10 000. A run goes to the canary when its bucket is less than the percentage times 100, and otherwise to the version of the channel. The chapter gives thirteen test vectors, among them the buckets 0, 9999 and buckets exactly at a threshold.
- **Analysis** (`H-ROLL-5` to `H-ROLL-7`). Windows follow one another from the move that set the canary, or from the moment the canary analysis came into force for the environment when that is later, each analysed when it ends under the analysis in force when it began. A change or removal of the analysis ends the window that has not ended without analysing it, and the next window begins at the change, or, after a removal, when an analysis comes into force again. A run belongs to the window in which it completed or failed; a cancelled run to none. The suites of the analysis score the runs of the window as records without `expected`, from their histories. The verdict is `wait` below `minRuns`; `promote` when at least one suite ran, every suite passed and at most `maxErrorRate` times the runs failed; and otherwise `abort`. Every comparison is exact, and a value exactly at its threshold does not stop a promotion, consistently with `H-EVAL-8` and `H-EVAL-12`.
- **Promotion and abort** (`H-ROLL-8`, `H-ROLL-9`). A promotion is a move of the version to the canary version, checked by `H-GATE-3` as every move is (`H-GATE-6`); when the check fails, the channel is unchanged and no later window of that canary is analysed. An abort removes the canary.
- **Shadow runs** (`H-ROLL-10` to `H-ROLL-13`). A shadow run has the input and the trigger of the live run and records the identifier of the live run. Nothing of it reaches the caller: the answer, the output, the stream and the callback are those of the live run. It moves no pointer, counts towards no gate or window and fires no `state` trigger: `H-TRIG-35` watches no run whose `run.started` has `shadow`, so neither the shadow run nor a child it starts, and the host excludes them before it dispatches any lifecycle event, so that a trigger on `run-started` fires once for a live run and its shadow. In it, the interpreter suppresses every effect whose action is not `read` and is not `model.invoke`, every human task and every approval. Each suppressed call is recorded in the history with the pinned skill, its input or arguments, and the error `effect-suppressed` listing the effects it would have had. A child of a shadow run is a shadow run.

### Conformance

- `http` cases: assignment by bucket, at a threshold, at 0 % and at 100 %, and at a fraction of a per cent; reading, setting and removing a canary and a shadow; a canary or a shadow on a draft, by a move and by an apply; a canary and a shadow admitted without a result of the drift gate that the policy requires, a canary raised to 100 % refused without one, and the version moved to the canary version refused for too few runs and for a drift beyond the gate and carried out when the drift holds; retiring a canary or a shadow version; a rollback; and the live run of a channel with a shadow. The chapter gives, for every rule, the types of the cases that can show it, and a citation by a case of another type does not count. A request to `startRun` MAY give `runId`, the identifier the runner makes the host give the run, so that a case can expect the version the run is assigned to; the response then shows that identifier. A request without `runId` through a channel whose canary takes more than 0 % and less than 100 % of the runs expects neither version alone, since the identifier the host chooses decides it.
- `eval` cases: the verdict of one window of a canary, with `given.canary` naming the channel and `expect.verdict` the verdict: promotion, values exactly at each threshold, an abort for a failing metric, for the error rate and for a regression, and `wait`. With `given.canary.history` — when the canary was set, every change of the canary analysis in force and when each run assigned to the canary ended — a case expects in `expect.windows` every window the host analyses, its runs and its verdict: an analysis enabled after the move, a change that ends the open window unanalysed, and an analysis enabled again after a gap.
- `decide` cases: the suppression of a skill step, a tool call, a guardrail and a human step in a shadow run, and a skill whose effects are all kept.
- `validation` cases: a canary percentage out of range and finer than a basis point, and a canary window of zero.

### Examples

A valid environment and policy:

```yaml
apiVersion: processgrid/v1alpha1
kind: Environment
metadata:
  name: prod
spec:
  channels:
    processes:
      sample-intake:
        stable:
          version: 1.4.0
          canary:
            version: 1.5.0
            percentage: 5
          shadow: 1.6.0-rc.1
---
apiVersion: processgrid/v1alpha1
kind: Policy
metadata:
  name: production-canary
spec:
  environments:
    - prod
  canary:
    suites:
      - intake-live-quality
    window: 1h
    minRuns: 200
    maxErrorRate: 0.02
```

An invalid one: a canary without `percentage` is `PGS001` at `/spec/channels/processes/sample-intake/stable/canary`; a canary analysis whose `window` is `0s` is `PGV085` at `/spec/canary/window`.

## Compatibility

A manifest that is valid today stays valid and keeps its meaning: a channel that points to a version alone has no canary and no shadow, and a policy without `canary` analyses none.

A runner of the conformance suite must change. An http case can give `runId` on a request, which the runner must make the host use. An eval case can give `given.canary` and `expect.verdict`, for which the runner asks the host to analyse a window instead of running a suite. And `effect-suppressed` is a new core error type. An engine must also read the object form of a channel pointer, report `PGV063` and `PGV064` for the canary and shadow versions, and copy `shadow` into the `run.started` of a child run.

## Alternatives

- **A channel per stage**, as today, with callers choosing the share. It leaves the share and the rollback to every caller, and gives no host anything to compare.
- **Random assignment, or assignment by input.** A random draw cannot be tested and differs between hosts. An assignment by input sends every run of one sample to the same version, but two runs with the same input are not the same request. The identifier is known before the run starts, is unique, and is what a case can fix.
- **Modulo 100 with whole percentages.** It is coarser than a canary of a fraction of a per cent needs; 10 000 buckets give basis points, and the 64-bit prefix keeps the bias of the modulo below one part in 10<sup>15</sup>.
- **The canary analysis as an eighth gate.** A gate decides whether a version may move, at the time of a move. A canary analysis decides when to move, of the host's own accord, from runs that a gate never sees. It sits beside the gates in the policy, and the promotion it makes is checked by the gates as every move is.
- **Cumulative windows.** Counting every run since the canary was set would let a long good history hide a recent regression. Each window decides from its own runs.
- **Suppressing a shadow run's effects by a stub executor.** The suppression would then be invisible in the history and differ between engines. The interpreter suppresses it instead, as part of its contract, and the decide cases show the commands.

## Security and privacy

A shadow run reads live inputs and calls models with them, under the connections of the environment: a shadow version sees every input that the live version sees, and its model provider receives them. An author MUST NOT give a channel a shadow whose model connections are not trusted with that data. A shadow run cannot write, send, delete or ask a person anything, and a skill that declares no effect is invoked: an author who relies on suppression must declare every effect of a skill, as the [effects](../docs/manifests/common.md#effects) of a skill already require.

A canary takes real traffic, and its effects are real: the gate conditions apply to it as to the version of the channel, except the drift gate, which only its live runs can satisfy and which its promotion requires; and an abort or a promotion is recorded as a move with its reason.

## Unresolved questions

- **Signals and human answers to a shadow run.** A signal sent to a live run is not sent to its shadow run, which therefore cannot pass a step that waits for one. Whether a host should mirror signals is open.
- **The live input of a shadow run that the shadow version cannot take.** No shadow run is created, and nothing records that. Whether the host should record the refusal, and where, is open.
- **Comparing a shadow run with its live run.** The history of a shadow run records the identifier of its live run, but no rule scores one against the other. Whether a policy should analyse shadow runs as it analyses a canary is left to a later RFC.
- **A promotion that a gate refuses.** The host then analyses no later window of the canary until a move changes it. Whether the host should report this beside the move history is open.

## Decision

—
