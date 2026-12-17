# The `wait` step

A `wait` step suspends its scope instance until exactly one thing happens, as its `until` says by its `type`: a length of time passes (`duration`), a point in time is reached (`timestamp`), a signal arrives (`signal`), or a condition becomes true (`condition`). While it waits, nothing of the run is held in memory ([I-SUSPEND-1](../interpreter.md#suspension-and-resumption)). The step reads `until`, `next`, `timeout` and `onError`, as [`wait`](../../docs/manifests/process.md#wait) defines them.

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step.

## A length of time or a point in time

**I-WAIT-1.** To enter a step whose `until` has the type `duration`: emit `schedule-step` for attempt 1 with the kind `wait`; when the step has a timeout, `start-timer` for `<A>/timeout`; then `start-timer` for `<A>/wait` with the `duration` in milliseconds as its `duration`.

**I-WAIT-2.** To enter a step whose `until` has the type `timestamp`: take its `timestamp`, evaluated when it is an expression, and write the instant it denotes as an RFC 3339 date-time in UTC with the suffix `Z`, whatever offset the manifest or the value was written with: `2026-03-02T08:00:00+01:00` becomes `2026-03-02T07:00:00Z`. The instant has the precision of a [`timestamp` of the expression profile](../../profiles/expression-cel.md#the-types-of-the-profile), a nanosecond: digits of the fraction after the ninth are dropped, not rounded. The fraction is written with the digits that remain, without trailing zeros, and is left out with its `.` when it is zero: `08:00:00.1200000009` is written `08:00:00.12`, and `08:00:00.000` is written `08:00:00`. `string(timestamp)` of the expression profile, which writes 3, 6 or 9 digits, has no part in this. A second of 60 that is not 23:59:60 in UTC is second 0 of the next minute: `2026-06-30T23:59:60+01:00` is written `2026-06-30T23:00:00Z`, with its fraction if it has one. An instant outside the [range of a `timestamp`](../../profiles/expression-cel.md#the-types-of-the-profile) of the expression profile, which runs from 0001-01-01T00:00:00Z to 9999-12-31T23:59:59.999999999Z, cannot be used, whether it is written in the manifest or evaluated: `0001-01-01T00:30:00+01:00` is before the range and `9999-12-31T23:59:60Z` after it. It counts as an evaluation that fails with `PGX308`. When the evaluation fails, emit `schedule-step`, then `fail-step` for attempt 1 with an error of type `expression-error`. Otherwise emit `schedule-step`; when the step has a timeout, `start-timer` for `<A>/timeout`; then `start-timer` for `<A>/wait` with the instant as its `at`. An instant in the past makes the timer fire at once ([C-APPLY-5](../commands.md#applying-commands)).

**I-WAIT-3.** On an effective `timer.fired` of `<A>/wait`: emit `complete-step` for attempt 1 with the output `{}`.

## A signal

**I-WAIT-4.** To enter a step whose `until` has the type `signal`: when a signal is available to it (I-WAIT-5), emit `schedule-step` for attempt 1 with the kind `wait`, then `complete-step` for attempt 1 with the signal's `payload`, or `{}` when it has none, as the output, and its `sequence` as `signal`. Otherwise emit `schedule-step`, then, when the step has a timeout, `start-timer` for `<A>/timeout`.

**I-WAIT-5.** A signal is **available** to a wait step when it is a `signal.received` whose `name` is the step's `signal`, it is effective, no `step.completed` in the current state names its sequence as `signal`, and, when the step gives a `payload` type, its payload, or `{}` when it has none, is valid against that type. A step that gives no `payload` type accepts every payload, of any JSON type, and a signal without one. The available signal is the one with the lowest sequence. A signal that no wait step consumes stays available for as long as the run is running; a signal whose payload does not have a step's payload type ends no wait of that step.

**I-WAIT-6.** On an effective `signal.received`: among the active wait steps on a signal of that name that have not completed and to which the signal is available, take the one whose first `step.scheduled` has the lowest sequence, and emit `complete-step` for it as in I-WAIT-4. When there is none, emit nothing: the signal stays available.

## A condition

**I-WAIT-7.** To enter a step whose `until` has the type `condition`: evaluate the `condition` in the scope instance of *A*. When the evaluation fails, emit `schedule-step`, then `fail-step` for attempt 1 with an error of type `expression-error`. When it is `true`, emit `schedule-step`, then `complete-step` for attempt 1 with the output `{}`. When it is `false`, emit `schedule-step`, then, when the step has a timeout, `start-timer` for `<A>/timeout`.

**I-WAIT-8.** On a `step.completed` that has `state`, in a scope instance that is running or not ([I-SCOPE-3](../interpreter.md#the-end-of-a-scope-instance)), after the other rules it triggers ([Which rules an event triggers](../interpreter.md#which-rules-an-event-triggers)): for each active wait step on a condition, in the order of its first `step.scheduled`, evaluate its condition with the current state. When it is `true`, emit `complete-step` for attempt 1 with the output `{}`; when the evaluation fails, emit `fail-step` for attempt 1 with an error of type `expression-error`; when it is `false`, emit nothing. The condition is evaluated when the step starts and again each time the state of the run changes.

## Timeout

**I-WAIT-9.** On an effective `timer.fired` of `<A>/timeout`: when the timer `<A>/wait` is running, emit `cancel-timer` for it. [I-TIMEOUT-2](../interpreter.md#timeouts) then emits `fail-step` with `timeout`.

**I-WAIT-10.** A wait step makes one attempt. Its completion is routed by [I-ROUTE-1](../interpreter.md#routing), which cancels its running timers; its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

## Output

The output of a wait step on a signal is the payload of the signal it consumed, as it is, or `{}` when the signal has none; that of every other wait step is `{}`. The static output type that [scope introspection](../../docs/validation.md#the-output-type-of-a-step) gives the step admits every such output: the payload type when the step gives one, which the payload has been checked against (I-WAIT-5), and otherwise the unconstrained type `{}`, since a signal can carry any JSON value. An output of that type is recorded, but no expression can read it ([`PGX217`](../../profiles/expression-cel.md#codes)); a process that uses the payload declares its type.
