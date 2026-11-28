# The `human` step

A `human` step creates a task for people and suspends its scope instance until someone answers it. The task is assigned to users or groups; an assignee claims it, may delegate it, and answers it with data of the step's form type. A deadline — a timeout or a due instant — can escalate the task to further assignees and finally fail the step. The step reads `title`, `form`, `assignees`, `timeout` or `due`, `escalations`, `next` and `onError` ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step; its task is identified by *A* ([E-ID-8](../events.md#identifiers)).

## Entry

**I-HUMAN-1.** To enter the step: evaluate the `title`, the `assignees`, each of which gives a principal ([E-ID-9](../events.md#identifiers)), and the `due` instant when the step has one. When an evaluation fails, emit `schedule-step` for attempt 1 with the kind `human`, then `fail-step` for attempt 1 with an error of type `expression-error`; when an assignee is not a principal, the same with `input-invalid`. Otherwise emit:

1. `schedule-step` for attempt 1 with the kind `human`;
2. `create-human-task` with the title and the assignees, in the order written, each once;
3. when the step has a `timeout`: `start-timer` for `<A>/deadline-0` with the timeout as its `duration`; when it has a `due` instant: `start-timer` for `<A>/deadline-0` with the instant as its `at`.

Who may claim, delegate and answer the task, and how its answer is validated, is in [E-HIST-8](../events.md#the-history) and [E-HIST-9](../events.md#the-history).

## Reactions

**I-HUMAN-2.** On an effective `human-task.answered`: emit `complete-step` for attempt 1 with the answer as its output. The deadline timer is cancelled by [I-ROUTE-1](../interpreter.md#routing).

**I-HUMAN-3.** On an effective `timer.fired` of `<A>/deadline-<L>`: when the step has an escalation with the position *L* + 1 in its `escalations`, counted from 1, emit `escalate-human-task` with the level *L* + 1 and that escalation's assignees, then `start-timer` for `<A>/deadline-<L+1>` with that escalation's timeout as its `duration`. Otherwise emit `time-out-human-task` with the level *L*, then `fail-step` for attempt 1 with an error of type `task-timed-out`, which the step's `onError` can route ([I-ERROR-1](../interpreter.md#failure-and-onerror)).

**I-HUMAN-4.** On `human-task.claimed` and `human-task.delegated`: emit nothing. They change who may answer, which the engine checks ([E-HIST-9](../events.md#the-history)).

**I-HUMAN-5.** When the activation is cancelled, its open task is withdrawn with `cancel-human-task` ([I-CANCEL-1](../interpreter.md#cancellation)).

**I-HUMAN-6.** A human step makes one attempt. Its completion is routed by [I-ROUTE-1](../interpreter.md#routing); its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

## Output

The output of a human step is the answer, valid against its form type.
