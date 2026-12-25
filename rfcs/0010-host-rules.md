# RFC 0010: The run-time rules of a host

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-24
- Decided: 2026-12-25
- Supersedes: —
- Superseded by: —

## Summary

A new chapter of the semantics, `semantics/host/`, states what a host of an engine does at run time, as numbered rules with the chapter letter `H`: when a trigger fires and what run it starts ([`triggers.md`](../semantics/host/triggers.md), `H-TRIG-n`), and how versions are applied, move through their lifecycle and are promoted to channels through the gates of policies ([`lifecycle.md`](../semantics/host/lifecycle.md), `H-LIFE-n` and `H-GATE-n`), and how a request is read where the contract leaves a choice ([`requests.md`](../semantics/host/requests.md), `H-REQ-n`). The `http` case format gains the value of a secret as test data and a fixed serialisation of request bodies, so that a correctly signed webhook request can be written as a case, and the gate results a host holds, so that a promotion can be refused or carried out by a case. Every rule a request to the control API can show is cited by an http case; the others are listed in their chapter as engine-tested, with the reason, and the coverage report is generated from both.

## Motivation

The chapter on triggers describes the members of each trigger type, and a few run-time requirements are scattered through it and through the chapter on the control API: that a signature is compared in constant time, that a skipped local time fires after the gap. Much is left open, and two hosts can differ on all of it while both read the text as written:

- when a cron schedule fires across a change to or from daylight saving time, and whether the times a gap skips fire once or several times;
- what `catchUp: one` records as the time of the firing, whether caught-up firings are subject to `overlap`, and which firing `overlap: queue` keeps;
- when a condition trigger with `debounce` fires, and what a failed poll does to the count;
- in which order a host checks the signature, the payload and the filter of a webhook request, and what it answers when the secret does not exist;
- who moves a version from `draft` to `validated` and `verified`, whether a host may do it on its own, and what it answers when a condition of a transition does not hold;
- which gate result counts when a gate ran more than once or in another environment, and whether a pointer moves when a policy is tightened;
- where a second rollback leads.

RFC 0009 left the conditions of the transitions and the record of a transition to a chapter on hosts; this is that chapter.

Example: a schedule `0,30 * * * *` in `Europe/Lisbon` on 29 March 2026. The local times 01:00 and 01:30 do not exist. One host fires twice at 01:00 UTC, another once, a third not at all. Under this proposal it fires once ([H-TRIG-20, H-TRIG-22](../semantics/host/triggers.md#schedule)).

A webhook request with a correct HMAC cannot be written as a conformance case today: the case format gives secrets by name only, and does not fix the bytes a runner sends for a body, over which the HMAC is computed.

## Proposal

### Schemas and profiles

None of the manifests. The case format changes as below.

### Semantics

A chapter letter `H` for the host, with the chapter [`semantics/host/triggers.md`](../semantics/host/triggers.md): enabling a trigger, one firing and one run, the record of the trigger and the input, when the channel is resolved; the `api` endpoint and its modes, the callback and the timeout, which answers a `sync` call with `202` and a `streaming` call only while no status has been sent for it, a stream that has begun going on to the final event of the run; verifying a webhook signature, constant time, verification before the body, unsigned webhooks, the payload and the receipt, which says `started: false`, without a run, for a filter that is false or fails and for an input that fails or is not of the input type; what makes a call or a delivery a retry of an earlier one: the callback of a call, and for a delivery the trigger and the header fields its filter or input reads, compared only after the signature verifies; cron instants across gaps and overlaps of daylight saving time, at most one firing for each instant, intervals, one-off times, jitter, missed firings and `catchUp`, `overlap`; event messages and their de-duplication; polling, arming, debounce, re-arming, cooldown and failed polls of condition triggers; state triggers; who may start a manual trigger; triggers of declared types. A table of twenty schedule instants across both changes of 2026 in two time zones, and in UTC, is checked by a test against the time zone database.

The normative sentences of [Trigger](../docs/manifests/trigger.md) and of the trigger endpoints of [the control API](../api/README.md#trigger-endpoints) are replaced by links to the rules, so that each requirement is stated once.

A second chapter, [`semantics/host/lifecycle.md`](../semantics/host/lifecycle.md): applying manifests or a package runs the static gate on every manifest of the request, with the checks of its environment for an `Environment` manifest, and an error rejects the whole request with `422` and stores nothing, while warnings come back with the result; a new version enters as `draft` and an identical one changes nothing, while other content under the same version is rejected and nothing of the request is applied; nothing is removed; a version changes its state only at a principal's request, by the transitions of the lifecycle; the host runs the static gate again to validate, since the versions a draft's references resolve to may have changed, requires a satisfied policy to verify, compatibility to release (`PGV062` at `/path/version`), and no channel pointing to retire; every transition and every move is recorded; runs keep their pins. Gate results are stored against the digest of the version, as what each gate measured; the latest result of each gate counts, in its environment for the gates that depend on one, and the policy of each environment decides at its own thresholds whether it passes. A promotion is refused with `PGV063` unless the policy is satisfied; a rollback is a move under the same conditions and is recorded as one, so that a second rollback undoes the first; the conditions of a pointer are checked when it moves — a move, a rollback, or an apply of the environment that gives a channel another version — and not while it stands, so that pointers stand when a policy changes and an apply that re-states a pointer is not a move. `PGV063` applies to a pointer that moves.

A third chapter, [`semantics/host/requests.md`](../semantics/host/requests.md), `H-REQ-n`, says how a host reads a request where the contract leaves a choice and which error answers a request that breaks two rules: the text of a parameter of the query is read as the type of its schema when it spells a value of that type, and an action on a task of a run that has ended is answered with `PGA003` alone. A trigger, which names no environment, is held in every environment of the host (`H-TRIG-39`), and a move to a version that does not exist is refused with `PGV063` like any other refused move.

The normative sentences of [Versions of manifests](../docs/versioning.md) on immutability, the rejection of transitions, the record of transitions, the pins of started runs and rollbacks, and the conditions in [the control API](../api/README.md), are replaced by links to the rules.

### Conformance

- `given.environments[].secretValues` of an http case: values of secrets by name, test data only, which a real host never holds in its state and never returns. A secret given a value exists in the store.
- A runner sends the body of a request as its canonical JSON, the serialisation the digest rule already defines, so that a header computed from the body's bytes is fixed by the case.
- An http case cites the rules of the host it exercises in `rules`. Every rule of the host is cited by an http case or listed in its chapter, in a table after the marker `<!-- engine-tested -->`, with the reason no request shows it. `pgspec generate` fails otherwise, and writes a section "Host rules" of `COVERAGE.md`.
- `given.registry.gateResults` of an http case: the gate results a host holds, each with the digest it is stored against, the gate, the values it measured that a policy compares with its thresholds — the numbers of errors and warnings of the static gate, the pass rate of unit tests and scenarios, whether each evaluation suite passed, the most severe security finding, the measurements of performance and drift — the environment and when. A result does not record whether it passed, because policies with different thresholds decide differently for the same result: each policy decides at its own thresholds when a pointer moves or a version is verified.
- Seven http cases on triggers: a signed request that starts a run, a signature in upper-case hexadecimal, a wrong signature, a signature without its prefix, a wrong signature with a body that is not of the payload type (401, not 422), a secret that does not exist, and a synchronous call past its timeout. Twenty-six http cases on the lifecycle and promotion: applying a new version, an identical one (a no-op) and other content under the same version (rejected, nothing applied); validating a draft and refusing one with a static error; verifying and refusing to verify; releasing, and refusing a breaking release; refusing to retire a version a channel points to, a retired version that stays retired, an unauthenticated transition, a retired version kept with its running run; a promotion refused for a failed gate, carried out when the gates pass, refused for a result of another digest, for an evaluation result of another environment and for a later failure, carried out with static and unit results of another environment, and a verified version promoted where unreleased versions are allowed and refused where they are not; rollbacks refused to a retired version and to one that no longer satisfies the policy, two rollbacks in a row, a rollback that leaves a running run its pins, and a pointer that stands after its policy changed. Eighteen existing cases of the trigger endpoints, the registry and the channels cite the rules they exercise; their expectations do not change.

### Examples

A request to the trigger `courier-delivery`, whose secret `courier/webhook-key` has the test value `courier-shared-key-for-tests`, with the body `{"sampleId":"S-000406"}` and the header `x-courier-signature: sha256=` followed by the hexadecimal HMAC-SHA256 of those bytes, is answered `202` with `{"started": true, "runId": …}`. The same request signed with another key is answered `401` with `PGA010` at `/headers/x-courier-signature`.

A request to point `stable` of `prod`, whose policy requires the gates `static`, `unit` and `evaluation`, to a released version whose only evaluation result was obtained in `staging` is answered `409` with `PGV063` at `/body/version`, and the channel keeps its pointer.

## Compatibility

No manifest changes meaning. A host whose behaviour the old text left open may have to change; behaviour the text required is unchanged. The additions to the case format, and the rule on how a runner serialises a body, are breaking for runners, which have to implement them before they run the suite of the release that contains them; no runner of http cases exists yet.

## Alternatives

- **A raw body in the case.** A request could give its body as text instead of data. It would make every case choose a serialisation, and a runner would have to send two kinds of body; one fixed serialisation that the specification already defines is smaller.
- **The signature as an input the runner computes.** A case could name the secret and let the runner compute the HMAC. That puts the algorithm under test into the runner and is code, not data.
- **Rules for the host in the chapter on triggers.** The chapter describes manifests; the host's behaviour cites the history, the control API and the clock. A chapter of the semantics with numbered rules lets cases cite them as decide cases cite the interpreter's.

## Security and privacy

`secretValues` holds secret values in a public suite. They are invented for the case and protect nothing; the format says that a real host never holds or returns them. The rules make a host verify a webhook before it reads its body and compare in constant time, and answer a request whose secret does not exist as one that does not verify, so that the answer does not tell a caller which secrets exist.

## Unresolved questions

- Whether a host that has no event bus, or no polling, may claim conformance; today every rule binds every host.
- How long a host remembers the identifiers of messages: 24 hours is proposed, as for idempotency keys.
- The exchange format of the records of transitions and moves, and an operation of the control API that reads them; until then those records are tested by an engine of its own.
- Whether a host may validate or verify a version on its own initiative. This proposal forbids it, so that the state of a version is the same on every host for the same requests.
- A rollback of a pointer that has no recorded move, such as a pointer of an `Environment` manifest the host was given with no history of moves. [H-GATE-5](../semantics/host/lifecycle.md#promotion) answers `PGA008` when the latest move created the channel. Proposed: the same `409` and `PGA008`, as for a pointer that its only move created. No case rolls back a pointer without a recorded move.
- The order of `PGA006` and `PGA005` for a claim by a principal who is not an assignee of a task that already has a claimant. Proposed: `PGA006` alone, so that a principal who may not act on a task learns nothing of its claim. No case combines the two.
- The members of a group. Which users belong to a `group:<id>` is the knowledge of the host and cannot be given in an http case. Proposed: an optional map of groups to their users in `given.environments` of the case format. No case assigns a task to a group or starts a manual trigger through one.

## Decision

Filled in by the maintainer when the RFC is accepted or rejected.
