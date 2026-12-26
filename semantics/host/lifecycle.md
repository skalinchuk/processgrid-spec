# Version lifecycle and promotion

How a host keeps the versions of its registry, moves them through their lifecycle, and promotes them to the channels of its environments through the gates of their policies. The states, the transitions between them, the digest and compatibility are defined in [Versions of manifests](../../docs/versioning.md); the gates and what it means to satisfy a policy in [Policy](../../docs/manifests/policy.md). This chapter says what a host does with them when it is asked through the [control API](../../api/README.md).

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The rules were proposed in [RFC 0010](../../rfcs/0010-host-rules.md). Every rule binds a host.

## Contents

- [Applying a version](#applying-a-version)
- [Transitions](#transitions)
- [Runs keep their versions](#runs-keep-their-versions)
- [Gate results](#gate-results)
- [Promotion](#promotion)
- [Rules no request shows](#rules-no-request-shows)

## Applying a version

**H-LIFE-1. Applying runs the static gate.** `applyManifests` and `applyPackage` MUST run the static gate on every manifest of the request — static validation of the manifests and their files together, with the manifests of the request and the versions of the registry to resolve their references — and, for an `Environment` manifest of the request, also the rules that validation checks for that environment (the context **E** of [static validation](../../docs/validation.md#what-is-checked-and-against-what)): among them that its connections and secrets resolve and that the effects its channels reach are permitted. When the gate reports a diagnostic of severity `error` about any manifest of the request, the host MUST reject the whole request with `422` and the diagnostics the gate reported, each naming its manifest in `source`, MUST store none of the manifests of the request, and MUST NOT go on to the other rules of this section. Otherwise the diagnostics of severity `warning` and `info` MUST be returned in the `diagnostics` of the result of the apply. A manifest of a [versioned kind](../../docs/versioning.md#identity) whose kind, name and version the registry does not hold MUST then be added to the registry as a new version in the state `draft`, with its [digest](../../docs/versioning.md#the-digest-rule), and the host MUST record who applied it, when, and the digest.

**H-LIFE-2. The same content again.** When a manifest is applied whose kind, name and version are those of a version of the registry and whose digest is that version's digest, the host MUST accept it and MUST change nothing: the version keeps its state, no transition is made, and the answer gives the digest and the state the version has.

**H-LIFE-3. Other content under the same version.** When a manifest is applied whose kind, name and version are those of a version of the registry and whose digest differs, the host MUST reject it with `409` and [`PGV059`](../../docs/validation.md#pgv059), with the name of the manifest in `source` and the pointer `/metadata/version`, and MUST apply none of the manifests of the request.

**H-LIFE-4. Nothing is removed.** A host MUST keep every version of its registry with its manifest, in whatever state, and MUST answer for a retired version as for any other, so that every run and every lockfile that pins its digest can still be explained.

## Transitions

The transitions a version may make, and their conditions, are the table of [Lifecycle](../../docs/versioning.md#lifecycle). A transition is requested with [`transitionVersion`](../../api/README.md#the-operations).

**H-LIFE-5. Only at a request.** A host MUST change the state of a version only by carrying out a transition that a principal requested, and MUST NOT move a version on its own initiative, not even when the condition of a transition holds. The principal of the request is the one who makes the transition; which principal may make which transition is the host's decision, behind its [authentication](../../api/README.md#authentication), and a request its principal may not make is answered with `403` and `PGA012`.

**H-LIFE-6. Allowed transitions.** A host MUST reject a transition that the table of the lifecycle does not have, from the state the version is in to the state the request asks for, with `409` and [`PGV061`](../../docs/validation.md#pgv061) at `/body/to`, and the version MUST keep its state. `retired` is final.

**H-LIFE-7. Validating.** To carry out `draft` → `validated`, the host MUST run the static gate on the version again — static validation of its manifest and its files, with the versions of its registry to resolve its references and without an environment — and MUST store the result against its digest ([H-GATE-1](#gate-results)), whether the draft passed the gate when it was applied ([H-LIFE-1](#applying-a-version)) or was given to the host otherwise, as the versions of the registry of an [http case](../../conformance/README.md#http) are: the versions its references resolve to may have changed since. When the gate reports a diagnostic of severity `error`, the host MUST reject the transition with `409` and `PGV061` at `/body/to`, and the version stays a draft.

**H-LIFE-8. Verifying.** A host MUST carry out `validated` → `verified` only when the version [satisfies](#gate-results) the policy of at least one environment it holds, and MUST otherwise reject it with `409` and `PGV061` at `/body/to`. The record of the transition names the environment and its policy.

**H-LIFE-9. Releasing.** A host MUST carry out `verified` → `released` only when the version is [compatible](../../docs/versioning.md#compatibility) with its previous version, or carries the version number a breaking change needs, and MUST otherwise reject it with `409` and [`PGV062`](../../docs/validation.md#pgv062) at `/path/version`.

**H-LIFE-10. Retiring.** A host MUST carry out a transition to `retired` only when no channel of any environment it holds points to the version, and MUST otherwise reject it with `409` and `PGV061` at `/body/to`.

**H-LIFE-11. The record of a transition.** A host MUST record every transition it carries out with:

| Field | Meaning |
| --- | --- |
| `from`, `to` | The two states. |
| `at` | When the transition happened: an RFC 3339 date and time with an offset. |
| `by` | The principal of the request. |
| `gates` | The gate results the transition relies on, each as [H-GATE-1](#gate-results) stores it; for `verified`, also the environment and the policy. Empty for the transitions that need no gate. |
| `reason` | The `reason` of the request, when it has one; for a deprecation, what to use instead. |

## Runs keep their versions

**H-LIFE-12. Pins do not move.** A transition of a version, the move of a channel and a rollback MUST NOT change the version or the pins of a run that has started: the run continues with them to its end, even when its version is deprecated or retired. A run that starts after a move pins the version the channel points to when it starts.

## Gate results

**H-GATE-1. Stored against the digest.** A host MUST store every gate result it obtains with the digest of the version it was obtained for, the gate, the values it measured that a policy can compare with its thresholds — as the [table of gates](../../docs/manifests/policy.md#the-gates) names them: for `static` the numbers of diagnostics of severity `error` and `warning`; for `unit` and `simulation` the proportion that passed; for `evaluation` whether each suite run for the version passed at the thresholds of the suite; for `security` the severity of the most severe finding; for `performance` the suites, the latencies at each percentile and the numbers of runs and of failed runs, from which the proportion of failed runs is exact, or no latency and no number when the run of a suite failed ([H-EVAL-15](evaluation.md#the-verdict-and-the-score-record)); for `drift` the suite, the window, the number of runs and the drift of each metric — when it ran, the digests of the suites it ran, and, for the gates `evaluation`, `performance` and `drift`, the environment it ran in. A result records what the gate observed, not whether it passed: one result can pass the policy of one environment and fail that of another. A result MUST count for the version whose digest it was stored with and for no other version.

**H-GATE-2. The results that count.** For each gate that the policy of an environment requires, the result that counts is the latest result of that gate for the digest of the version: for the gates `evaluation`, `performance` and `drift`, the latest obtained in that environment; for the others, the latest obtained anywhere. The result that counts **passes** the policy when its measured values meet the thresholds of that policy for the gate, as the [table of gates](../../docs/manifests/policy.md#the-gates) defines them, and the host MUST decide this with the thresholds of the policy that applies to the environment at the time it decides, when a pointer moves or a version is verified. A version **satisfies** the policy when the result that counts for every gate it requires exists and passes, as [Promotion](../../docs/manifests/policy.md#promotion) defines; a later result that does not pass therefore withdraws an earlier one that did. An environment to which no policy applies requires no gate.

## Promotion

**H-GATE-3. Promotion.** A host MUST point a channel of an environment to a version, with [`moveChannel`](../../api/README.md#the-operations), only when the version exists and is one that [Lifecycle](../../docs/versioning.md#lifecycle) lets a channel of that environment point to — in a state that allows it, and satisfying the policy of the environment by [H-GATE-2](#gate-results), or, for a canary version of more than 0 % and less than 100 % and for a shadow version, every gate of that policy but `drift` ([H-ROLL-1](rollouts.md#the-canary-and-the-shadow-of-a-channel)) — when the move is asked for. It MUST otherwise reject the move with `409` and [`PGV063`](../../docs/validation.md#pgv063) at `/body/version`, and the channel MUST keep its pointer. A version that does not exist is answered so too, and not with `404` and `PGA001`: the version is a value of the body that the move asks the channel to take, not a resource the path of the request names.

**H-GATE-4. The record of a move.** A host MUST record every move of a channel with the environment, the kind and name of the process or agent, the channel, the version it moved from and to, when, the principal of the request, its `reason`, and the gate results by which the version satisfied the policy.

**H-GATE-5. Rollback.** A rollback MUST move a channel to the version its latest move moved it from, under the conditions of [H-GATE-3](#promotion), checked when the rollback is asked for; when they do not hold, the host MUST reject it with `409` and `PGV063` at `/path/channel`, and when the latest move created the channel, with `409` and [`PGA008`](../../api/README.md#pga008) at `/path/channel`. A rollback is a move, and is recorded as one ([H-GATE-4](#promotion)): a second rollback moves the channel back to the version the first moved it from.

**H-GATE-6. Pointers are checked when they move.** A pointer **moves** when `moveChannel` points it to a version, when `rollBackChannel` moves it back, when an `Environment` manifest is applied that gives the channel another version than the one it points to, or gives a channel the environment does not have yet, and when a host promotes the canary of a channel ([H-ROLL-8](rollouts.md#promotion-and-abort)). The canary version and the shadow version of a channel are pointers too, and move as [H-ROLL-1](rollouts.md#the-canary-and-the-shadow-of-a-channel) says. The conditions of [H-GATE-3](#promotion) MUST be checked for every move, and at no other time; a move by an apply that does not meet them is a `PGV063` of the static gate at the pointer in the manifest, and the apply is rejected by [H-LIFE-1](#applying-a-version). An apply of the environment that gives a channel the version it already points to, or that changes only other members of the environment, does not move that pointer, and the host MUST NOT check the conditions of H-GATE-3 for it. A change of a policy, a new gate result and a transition of a version MUST NOT move or remove a pointer either. A pointer to a version that no longer satisfies the policy of its environment therefore stands: runs started through it pin that version, and the conditions apply again when it next moves.

## Rules no request shows

As for [trigger dispatch](triggers.md#rules-no-request-shows), the rules below cannot be shown by a request to the control API, and are listed with the reason; every other rule of this chapter is cited by an http case.

<!-- engine-tested -->
| Rule | Why no request shows it |
| --- | --- |
| `H-LIFE-11` | No operation of the control API reads the record of a transition. |
| `H-GATE-4` | No operation of the control API reads the record of a move; a rollback shows only the version a move came from, which H-GATE-5 cites. |
