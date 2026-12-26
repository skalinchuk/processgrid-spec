# Trigger dispatch

When a host fires a trigger, and what run the firing starts. A **host** is the program that runs an engine as a service ([The control API](../../api/README.md)); it holds the triggers of each environment, watches their sources, and starts runs through the engine. The members of each trigger type, its context and its static rules are in [Trigger](../../docs/manifests/trigger.md); this chapter says what a host does with them at run time.

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The rules were proposed in [RFC 0010](../../rfcs/0010-host-rules.md), except H-TRIG-40, proposed in [RFC 0013](../../rfcs/0013-drift-breach.md), and the exclusion of shadow runs from H-TRIG-35, proposed in [RFC 0012](../../rfcs/0012-canary-and-shadow.md). Every rule binds a host.

## Contents

- [Firing and the run it starts](#firing-and-the-run-it-starts)
- [`api`](#api)
- [`webhook`](#webhook)
- [Retries of an endpoint](#retries-of-an-endpoint)
- [`schedule`](#schedule)
- [`event`](#event)
- [`condition`](#condition)
- [`state`](#state)
- [`manual`](#manual)
- [`channel`](#channel)
- [Rules no request shows](#rules-no-request-shows)

## Firing and the run it starts

A trigger **fires** when its source produces an occurrence: a call or a request reaches its endpoint, a time of its schedule comes, a message arrives, a condition becomes true, a lifecycle event occurs, or a person starts it. The **context** of the firing is the value of the scope `trigger` that the [table of contexts](../../docs/manifests/trigger.md#input-and-the-scope-trigger) gives for its type.

**H-TRIG-1. Enabled.** A trigger is **enabled** in an environment from the moment the host holds its manifest in that environment until the host removes it or replaces it with a manifest of other content. A host MUST NOT fire a trigger that is not enabled. A replaced trigger is a new trigger: its schedule, its arming and the messages it remembers start afresh.

**H-TRIG-39. The environments of a trigger.** A `Trigger` manifest names no environment. A host MUST hold every `Trigger` manifest it holds in every environment it holds, so that its endpoint is reached, and its run started, through any of them: the run is started in the environment of the request, through the channel `target.channel` of that environment.

**H-TRIG-2. One firing, one run.** When an enabled trigger fires, the host MUST evaluate its `filter`, when it has one, over the context, and then the input of the run ([H-TRIG-4](#firing-and-the-run-it-starts)). When the filter, if any, is `true` and the input evaluates to a value of the input type of the process, the host MUST start exactly one run of the process that `target.process` names, through the channel that `target.channel` names, in the environment that holds the trigger. Otherwise — the filter is `false` or its evaluation fails, or the input fails or is not of the input type — the host MUST start no run for that firing.

**H-TRIG-3. The record of the trigger.** The `run.started` of a run that a trigger started MUST record, in `trigger`, the `name` of the trigger manifest, its `type`, and the context of the firing as `context`.

**H-TRIG-4. The input.** The input of the run MUST be the value of the trigger's `input`, evaluated over the context; without `input`, the `payload` of the context for a type whose context has one, and the empty object otherwise. For `api` and `manual` the input is the body of the call or the answer of the form. When the evaluation of `input` fails, or its value does not have the input type of the process, the host MUST start no run.

**H-TRIG-5. The version.** The host MUST resolve the target channel when it starts the run, not when the trigger fired, and pin the version it points to as [Channels](../../docs/versioning.md#channels) requires. A firing that waits — a queued firing ([H-TRIG-27](#schedule)) or a firing caught up after a pause ([H-TRIG-26](#schedule)) — therefore starts the version the channel points to when its run starts.

## `api`

The endpoint of an `api` trigger is the operation [`callApiTrigger`](../../api/README.md#the-operations) of the control API; `deliverWebhook` is that of a `webhook` trigger.

**H-TRIG-6. The endpoint.** A request to the endpoint of a trigger that the environment does not hold, or that is of another type than the endpoint serves, MUST be answered with `404` and [`PGA001`](../../api/README.md#pga001) at `/path/trigger`, and MUST start no run.

**H-TRIG-7. The input of a call.** The body of a call is the input of the run. A body that does not have the input type of the target process MUST be rejected with `422` and the diagnostics of the [schema violation](../../docs/diagnostics.md#diagnostics-of-a-schema-violation) at `/body/...`, and MUST start no run.

**H-TRIG-8. `sync`.** A call to a trigger of the mode `sync` MUST be answered, once the run has ended, with `200` and the `runId` and the `state` of the run, with its `output` when it completed and its `error` when it failed.

**H-TRIG-9. `async`.** A call to a trigger of the mode `async` MUST be answered at once with `202` and the run, as `listRuns` gives it.

**H-TRIG-10. The callback.** The header `Callback-Url` of a call is an absolute URL of the scheme `https`, as the contract requires. A host MAY restrict by a delivery policy of its own the URLs it posts to; a call whose callback that policy does not admit MUST be answered with `403` and [`PGA012`](../../api/README.md#pga012), and MUST start no run. When a call that is answered with `202` has the header `Callback-Url`, the host MUST post the run, as `getRun` gives it, to that URL once the run has ended. A host SHOULD try again when the post fails, and MUST NOT post the run more than once after one of the posts has been answered with a status below `300`.

**H-TRIG-11. `streaming`.** A call to a trigger of the mode `streaming` MUST be answered with `200` and the media type `text/event-stream`: a stream of server-sent events in which each event of the history of the run, from `run.started` on and in the order of `sequence`, is one server-sent event whose name is the `type` of the event and whose data is the event as JSON. The host MUST send the status and the first event no later than when it records `run.started`, and the stream MUST end after the final event of the run. Once the host has sent the status `200`, the stream MUST go on in this way to the final event of the run, however long the run lasts: the `timeout` of the trigger no longer applies to the call ([H-TRIG-12](#api)).

**H-TRIG-12. The timeout.** A call to a trigger of the mode `sync` that is still open when the `timeout` of the trigger has passed since it arrived MUST be answered as a call of the mode `async` is ([H-TRIG-9](#api)), with `202`. A call to a trigger of the mode `streaming` MUST be answered so only when the host has sent no status for it when the `timeout` passes; a host MUST NOT send a second status for a call. In both modes the run continues.

## `webhook`

**H-TRIG-13. Verifying a signature.** For a trigger whose `signature` has the `scheme` `hmac`, a request verifies when all of these hold, and in no other case:

1. the secret that `secret` names exists in the secret store of the environment;
2. the request has the header that `header` names, compared without regard to case;
3. the value of the header begins with `prefix`, when the trigger gives one;
4. the rest of the value, after `prefix`, is the HMAC ([RFC 2104](https://www.rfc-editor.org/rfc/rfc2104)) with the hash `algorithm`, computed with the bytes of the secret's value, in UTF-8, as the key over the exact bytes of the body of the request as it arrived, written in `encoding`: for `hex`, two hexadecimal digits for each byte, in upper or lower case; for `base64`, the alphabet of [RFC 4648](https://www.rfc-editor.org/rfc/rfc4648#section-4) with padding.

A request that does not verify MUST be answered with `401` and [`PGA010`](../../api/README.md#pga010) at `/headers/<header>`, the name of the header in lower case, or at `/headers` when the request does not have the header, and MUST start no run.

**H-TRIG-14. Constant time.** A host MUST compare the signature of a request with the HMAC it computes in a time that does not depend on how many of their bytes agree.

**H-TRIG-15. Verification comes first.** A host MUST verify the signature of a request before it reads its body for any other purpose. A request that does not verify is answered by [H-TRIG-13](#webhook) whatever its body is: its body is not validated against the `payload` type and the `filter` is not evaluated.

**H-TRIG-16. Unsigned webhooks.** For a trigger whose `signature` has the `scheme` `none`, every request verifies, whatever header fields it has.

**H-TRIG-17. The payload.** A verified request whose body does not have the `payload` type of the trigger MUST be rejected with `422` and the diagnostics of the [schema violation](../../docs/diagnostics.md#diagnostics-of-a-schema-violation) at `/body/...`, and MUST start no run.

**H-TRIG-18. The receipt.** A verified request whose body has the `payload` type MUST be answered with `202` and a receipt: `{started: true, runId}` when it started a run by [H-TRIG-2](#firing-and-the-run-it-starts), and `{started: false}`, without `runId`, when it started none — because the filter of the trigger was `false` or its evaluation failed, or because the `input` of the trigger failed to evaluate or gave a value that does not have the input type of the process ([H-TRIG-4](#firing-and-the-run-it-starts)). A receipt has `runId` exactly when `started` is `true`.

## Retries of an endpoint

A client that may not receive the answer to a call or a delivery sends it again with the same `Idempotency-Key` ([Idempotency](../../api/README.md#idempotency)). What a host remembers with the key, and so what makes a request a retry, includes what the endpoint reads beyond the path, the body and the principal.

**H-TRIG-38. The identity of a retry.** For `callApiTrigger`, the request that a host remembers with an idempotency key MUST include, beside the operation, the path, the body and the principal, the value of the header `Callback-Url`, or its absence. For `deliverWebhook`, which has no principal, it MUST include the trigger, the body, and the value, or the absence, of every header field that the `filter` or the `input` of the trigger reads: a field that an expression reads as `trigger.headers.<name>` or `trigger.headers["<name>"]`, and every field of the request when an expression reads `trigger.headers` in any other way. A request whose key the host remembers with another identity MUST be rejected with `422` and [`PGA009`](../../api/README.md#pga009), and MUST start no run. The host MUST decide whether a request is a retry only after it has authenticated a call, or verified the signature of a delivery ([H-TRIG-13](#webhook)): a delivery that does not verify MUST be answered with `401` and `PGA010` whatever key it has, and MUST NOT be answered with the answer remembered for its key.

## `schedule`

A schedule trigger fires at **due instants**: the instants its `schedule` gives. A due instant is an instant of time, written in UTC; the cron form gives local times, which become instants in the time zone of the trigger.

**H-TRIG-19. Cron.** The due instants of a schedule of the form `cron` are the instants at which the local time in `timeZone`, or in `UTC` when the trigger gives none, has the seconds 0 and matches the cron expression as [Trigger](../../docs/manifests/trigger.md#schedule) defines it, except as H-TRIG-20 and H-TRIG-21 say.

**H-TRIG-20. A gap.** When a change of the offset of the time zone skips local times, as a change to daylight saving time does, a matched local time that the change skips MUST be due at the first instant after the gap: the instant of the change.

**H-TRIG-21. An overlap.** When a change of the offset repeats local times, as the end of daylight saving time does, a matched local time that occurs twice MUST be due at its first occurrence only.

**H-TRIG-22. One firing for each instant.** A trigger MUST fire at most once for any instant. Matched local times that become the same instant, such as the times a gap skips and the first time after it, are one due instant.

**H-TRIG-23. Interval.** The due instants of a schedule of the form `interval` are the instant one `interval` after the trigger was enabled ([H-TRIG-1](#firing-and-the-run-it-starts)), and every `interval` after that. The interval is elapsed time: neither the time zone nor a change of its offset moves the due instants.

**H-TRIG-24. Once.** The one due instant of a schedule of the form `once` is `at`. When `at` lies before the moment the trigger was enabled, the trigger has no due instant and never fires.

**H-TRIG-25. Jitter.** With `jitter`, a host MUST fire for a due instant *S* at *S* + *d*, where *d* is a duration chosen at random, independently for each firing, between zero and `jitter`, both included. Without `jitter` it MUST fire at *S*, as soon as it can. Jitter moves no other due instant. The context of the firing records *S* as `scheduledFor` and the instant it fired as `firedAt`, so that the delay is part of the history of the run.

**H-TRIG-26. Missed firings and `catchUp`.** A due instant is **missed** when the trigger was enabled at it and the host could not fire, for example because it was stopped. When the host can fire again, at an instant *R*, it MUST handle the firings it missed since it last could as `catchUp` says, without jitter:

- `skip`, the default: it fires for none of them;
- `one`: when it missed at least one, it fires once, at *R*, with the context of the latest missed due instant as `scheduledFor`;
- `all`: it fires once for each missed due instant, in the order of the instants, each with its own `scheduledFor`.

A due instant before the trigger was enabled is not missed.

**H-TRIG-27. `overlap`.** When the trigger fires while a run it started earlier has not ended, the host MUST handle the firing as `overlap` says:

- `skip`, the default: it starts no run for the firing;
- `allow`: it starts the run as for any firing;
- `queue`: it holds the firing, and starts its run when no run the trigger started is running. At most one firing is held: a later firing replaces the one that is held;
- `replace`: it requests the cancellation of every run the trigger started that has not ended, recording `run.cancel-requested` in each, and starts the run of the firing without waiting for them to end.

Caught-up firings ([H-TRIG-26](#schedule)) are firings like any other and are handled in their order, so that `catchUp: all` with `overlap: skip` starts the run of the first missed instant only, while that run lasts.

The table below applies H-TRIG-19 to H-TRIG-22 to two time zones across both changes of 2026 and to UTC, which has none. Each row is one matched local time of the cron expression; *first* and *second* tell the two occurrences of a local time that occurs twice apart. A test of the checker of this repository computes each instant from the time zone database and compares it with the table.

<!-- schedule-instants -->
| Time zone | Cron | Local time | Occurrence | Fires at |
| --- | --- | --- | --- | --- |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-03-29 00:30 | only | 2026-03-29T00:30:00Z |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-03-29 01:00 | skipped | 2026-03-29T01:00:00Z, the first instant after the gap |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-03-29 01:30 | skipped | 2026-03-29T01:00:00Z, the same firing |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-03-29 02:00 | only | 2026-03-29T01:00:00Z, the same firing |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-03-29 02:30 | only | 2026-03-29T01:30:00Z |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-10-25 00:30 | only | 2026-10-24T23:30:00Z |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-10-25 01:00 | first | 2026-10-25T00:00:00Z |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-10-25 01:30 | first | 2026-10-25T00:30:00Z |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-10-25 01:00 | second | does not fire |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-10-25 01:30 | second | does not fire |
| `Europe/Lisbon` | `0,30 * * * *` | 2026-10-25 02:00 | only | 2026-10-25T02:00:00Z |
| `America/New_York` | `30 2 * * *` | 2026-03-07 02:30 | only | 2026-03-07T07:30:00Z |
| `America/New_York` | `30 2 * * *` | 2026-03-08 02:30 | skipped | 2026-03-08T07:00:00Z, the first instant after the gap |
| `America/New_York` | `30 2 * * *` | 2026-03-09 02:30 | only | 2026-03-09T06:30:00Z |
| `America/New_York` | `30 1 * * *` | 2026-10-31 01:30 | only | 2026-10-31T05:30:00Z |
| `America/New_York` | `30 1 * * *` | 2026-11-01 01:30 | first | 2026-11-01T05:30:00Z |
| `America/New_York` | `30 1 * * *` | 2026-11-01 01:30 | second | does not fire |
| `America/New_York` | `30 1 * * *` | 2026-11-02 01:30 | only | 2026-11-02T06:30:00Z |
| `UTC` | `30 1 * * *` | 2026-03-29 01:30 | only | 2026-03-29T01:30:00Z |
| `UTC` | `30 1 * * *` | 2026-10-25 01:30 | only | 2026-10-25T01:30:00Z |

In Lisbon the clocks move from 01:00 to 02:00 on 29 March, at 01:00 UTC, and back from 02:00 to 01:00 on 25 October, at 01:00 UTC; in New York from 02:00 to 03:00 on 8 March, at 07:00 UTC, and back from 02:00 to 01:00 on 1 November, at 06:00 UTC. A half-hourly schedule in Lisbon therefore fires once at 01:00 UTC on 29 March for three matched local times, and does not fire between 00:30 and 02:00 UTC on 25 October, while the local times 01:00 and 01:30 come round a second time.

## `event`

**H-TRIG-28. A message.** A trigger of the type `event` fires for each message that arrives on its `topic` of the environment's event bus. A message whose payload does not have the `payload` type of the trigger MUST start no run.

**H-TRIG-29. One run for each message.** A host MUST start at most one run of a trigger for the messages that have the same identifier, however often the bus delivers them, and MUST remember the identifier of every message for which it started a run for at least 24 hours.

## `condition`

A poll whose skill completes is **successful**; its value is the output of the skill. A successful poll is **true** or **false** by the value of the `condition` evaluated over its context.

**H-TRIG-30. Polling.** A host MUST poll the source of an enabled trigger of the type `condition` when the trigger is enabled and every `interval` after that: each poll invokes the skill that `source.uses` names with the literal input `source.with`.

**H-TRIG-31. Edge, not level.** The trigger is **armed** when it is enabled. An armed trigger MUST fire at a true poll *P* when every successful poll from a true poll *F* to *P* was true and *P* is at least `debounce` after *F*; without `debounce`, at the first true poll. The context of the firing is that of *P*. Once it has fired, the trigger is **disarmed** and MUST NOT fire again until it is armed again. A condition that is already true when the trigger is enabled fires it at the first poll that satisfies `debounce`.

**H-TRIG-32. Re-arming.** With `rearm: when-false`, the default, a disarmed trigger MUST be armed again at the first false poll. With `rearm: never`, it MUST NOT be armed again while it is enabled. A false poll also ends the run of true polls that `debounce` counts.

**H-TRIG-33. `cooldown`.** An armed trigger MUST NOT fire at a poll earlier than `cooldown` after it last fired. It stays armed, and fires at the first later poll at which H-TRIG-31 holds and the cooldown has passed.

**H-TRIG-34. A failed poll.** A poll whose skill fails, or whose `condition` cannot be evaluated, is neither true nor false: it MUST NOT fire, arm or disarm the trigger, and it does not end the run of true polls that `debounce` counts.

## `state`

**H-TRIG-35. Lifecycle events.** A trigger of the type `state` MUST fire once for each occurrence of a lifecycle event it names, as [Lifecycle events of state triggers](../events.md#lifecycle-events-of-state-triggers) defines it, in the history of a run of its `process`, in any version, that executes in the environment that holds the trigger and is not a shadow run. A **shadow run** here is a run whose `run.started` has `shadow`: the shadow run of a channel ([H-ROLL-10](rollouts.md#shadow-runs)) and every child run a shadow run starts ([H-ROLL-13](rollouts.md#suppressed-effects)). The host MUST exclude a shadow run before it dispatches an occurrence to any trigger: no event of its history — `run.started`, its final event, a change of state, an event of a step or a task — fires a `state` trigger, whatever events the trigger names, so that a run started through a channel with a shadow fires a trigger that names `run-started` once, for the live run. With `steps`, an event of a step or a task fires it only when it is of one of the steps it names.

**H-TRIG-40. Drift breaches.** A trigger of the type `state` that names `drift-breached` MUST fire once for each event `drift.breached` ([H-DRIFT-9](drift.md#the-event)) that the host records for a version of its `process` in the environment that holds the trigger, with the context `{"event": "drift-breached", "drift": d}`, where *d* is the event as the host recorded it, and at no other time. `steps` does not apply to it.

## `manual`

**H-TRIG-36. Who may start it.** A trigger of the type `manual` fires when a person submits the form the host generates from the input type of the target process. The host MUST start the run only when the person is listed in `allowed`, directly as `user:<id>` or through a `group:<id>` they belong to, or, without `allowed`, when the environment permits them to start runs of the process; and only when the answer has the input type of the process. Otherwise it MUST start no run.

## `channel`

**H-TRIG-37. Declared types.** When a trigger of the type `channel` fires, and with what context, is decided by the implementation of its declared trigger type that the package provides. A host MUST give a context of the context schema that the package declares, and MUST then start the run as [H-TRIG-2](#firing-and-the-run-it-starts) to [H-TRIG-5](#firing-and-the-run-it-starts) say.

## Rules no request shows

The conformance suite tests a host with cases of the type [`http`](../../conformance/README.md#http): a state, requests to the control API, and the responses expected for them. A rule that no request to the control API can show is tested by an engine of its own, and is listed here with the reason. [`COVERAGE.md`](../../conformance/COVERAGE.md#host-rules) lists every other rule with the http cases that cite it; `pgspec generate` fails when a rule is in neither list, or in both.

<!-- engine-tested -->
| Rule | Why no request shows it |
| --- | --- |
| `H-TRIG-1` | The control API has no operation that removes a trigger, so no case can disable a trigger in the middle of its requests, and a trigger is enabled from the start of every case that gives it. |
| `H-TRIG-5` | The firings that wait, queued and caught-up firings, come from schedules, which no request drives. |
| `H-TRIG-10` | The host posts the run to a URL that a runner would have to receive; a case never names a network address. |
| `H-TRIG-14` | The time a host takes to compare is not part of a response. |
| `H-TRIG-19` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-20` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-21` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-22` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-23` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-24` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-25` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-26` | Missed firings need a host that was stopped, which no request can show. |
| `H-TRIG-27` | A schedule fires at times of the clock, which no request drives and a case does not depend on. |
| `H-TRIG-28` | A message arrives through the event bus of the environment, not through the control API. |
| `H-TRIG-29` | A message arrives through the event bus of the environment, not through the control API. |
| `H-TRIG-30` | A source is polled at times of the clock, which no request drives. |
| `H-TRIG-31` | A source is polled at times of the clock, which no request drives. |
| `H-TRIG-32` | A source is polled at times of the clock, which no request drives. |
| `H-TRIG-33` | A source is polled at times of the clock, which no request drives. |
| `H-TRIG-34` | A source is polled at times of the clock, which no request drives. |
| `H-TRIG-35` | The run that a lifecycle event starts begins after the response to the request that caused the event, at a moment for which no later request of a case can wait; so no case can count the runs a live run, its shadow run and the child of the shadow run start, and no request can name that child, whose identifier the host chooses. |
| `H-TRIG-36` | The form of a manual trigger is not an operation of the control API. |
| `H-TRIG-37` | When a declared trigger type fires is decided by its package, not by a request. |
| `H-TRIG-40` | A host records a drift breach of its own accord at the end of a window of its clock, which no request drives. |