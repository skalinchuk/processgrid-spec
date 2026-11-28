# The `wait` step

A `wait` step suspends its scope instance until exactly one thing happens: a length of time passes (`duration`), an instant is reached (`until`), a signal arrives (`signal`), or a condition becomes true (`condition`). While it waits, nothing of the run is held in memory ([I-SUSPEND-1](../interpreter.md#suspension-and-resumption)). The step reads one of these members, and `next`, `timeout` and `onError` ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step.

## A length of time or an instant

**I-WAIT-1.** To enter a step with `duration`: emit `schedule-step` for attempt 1 with the kind `wait`; then `start-timer` for `<A>/wait` with the duration in milliseconds as its `duration`.

**I-WAIT-2.** To enter a step with `until`: evaluate it to an instant, written in UTC as the expression profile converts a timestamp to JSON. When the evaluation fails, emit `schedule-step`, then `fail-step` for attempt 1 with an error of type `expression-error`. Otherwise emit `schedule-step`, then `start-timer` for `<A>/wait` with the instant as its `at`. An instant in the past makes the timer fire at once ([C-APPLY-5](../commands.md#applying-commands)).

**I-WAIT-3.** On an effective `timer.fired` of `<A>/wait`: emit `complete-step` for attempt 1 with the output `null`.

## A signal

**I-WAIT-4.** To enter a step with `signal`: when a signal is available to it (I-WAIT-5), emit `schedule-step` for attempt 1 with the kind `wait`, then `complete-step` for attempt 1 with the signal's `payload`, or `null` when it has none, as the output, and its `sequence` as `signal`. Otherwise emit `schedule-step`, then, when the step has a timeout, `start-timer` for `<A>/timeout-1`.

**I-WAIT-5.** A signal is **available** to a wait step when it is a `signal.received` with the step's signal name, it is effective, no `step.completed` in the current state names its sequence as `signal`, and, when the step gives a payload type, its payload is valid against that type. The available signal is the one with the lowest sequence. A signal that no wait step consumes stays available for as long as the run is running.

**I-WAIT-6.** On an effective `signal.received`: among the active wait steps on a signal of that name that have not completed and to which the signal is available, take the one whose first `step.scheduled` has the lowest sequence, and emit `complete-step` for it as in I-WAIT-4. When there is none, emit nothing: the signal stays available.

## A condition

**I-WAIT-7.** To enter a step with `condition`: evaluate it in the scope instance of *A*. When the evaluation fails, emit `schedule-step`, then `fail-step` for attempt 1 with an error of type `expression-error`. When it is `true`, emit `schedule-step`, then `complete-step` for attempt 1 with the output `null`. When it is `false`, emit `schedule-step`, then, when the step has a timeout, `start-timer` for `<A>/timeout-1`.

**I-WAIT-8.** On an effective `step.completed` of any activation, after the other rules it triggers ([Which rules an event triggers](../interpreter.md#which-rules-an-event-triggers)): for each active wait step on a condition, other than the activation that completed, in the order of its first `step.scheduled`, evaluate its condition with the current state. When it is `true`, emit `complete-step` for attempt 1 with the output `null`; when the evaluation fails, emit `fail-step` for attempt 1 with an error of type `expression-error`; when it is `false`, emit nothing. Only a completed step changes the values a condition can read — the `state` and the `steps` — so the condition is evaluated exactly when it can have changed.

## Timeout

**I-WAIT-9.** On an effective `timer.fired` of `<A>/timeout-1` of a step on a signal or a condition: emit `fail-step` for attempt 1 with an error of type `timeout`.

**I-WAIT-10.** A wait step makes one attempt. Its completion is routed by [I-ROUTE-1](../interpreter.md#routing); its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

## Output

The output of a wait step on a signal is the payload of the signal it consumed, or `null`; that of every other wait step is `null`.
