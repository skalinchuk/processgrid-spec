# The `human` step

A `human` step creates a task for people and suspends its scope instance until someone answers it. The task is assigned to users and groups; an assignee claims it, the claimant may delegate it to another user, and an answer of the step's form type completes the step. `dueIn` marks the task overdue; `timeout` and `onTimeout` decide what happens when no answer comes. The step reads `title`, `instructions`, `form`, `assignees`, `dueIn`, `timeout`, `onTimeout`, `next` and `onError`, as [`human`](../../docs/manifests/process.md#human) defines them.

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step; its task is identified by *A* ([E-ID-8](../events.md#identifiers)).

## Entry

**I-HUMAN-1.** To enter the step: evaluate the `title`, the `instructions`, which are texts ([I-DECIDE-8](../interpreter.md#the-contract)), and then each assignee that is an expression, in the order written. When an evaluation fails, emit `schedule-step` for attempt 1 with the kind `human`, then `fail-step` for attempt 1 with an error of type `expression-error`. When every evaluation succeeds but the title is empty or an assignee is not a principal ([E-ID-9](../events.md#identifiers)), emit the same with `input-invalid`. Otherwise emit:

1. `schedule-step` for attempt 1 with the kind `human`;
2. `create-human-task` with the title and, when the step has them, the instructions, both within their bounds ([I-DECIDE-8](../interpreter.md#the-contract)), and the assignees, in the order written, each once: an assignee that appears more than once, written again or evaluated to a principal already listed, keeps the position of its first appearance;
3. when the step has a `dueIn`: `start-timer` for `<A>/due` with it as its `duration`;
4. when the step has a `timeout`: `start-timer` for `<A>/deadline-0` with it as its `duration`.

Who may claim, delegate and answer the task, and how its answer is validated, is in [E-HIST-8](../events.md#the-history) and [E-HIST-9](../events.md#the-history).

## Reactions

**I-HUMAN-2.** On an effective `human-task.answered`: emit `complete-step` for attempt 1 with the answer as its output. Its running timers are cancelled by [I-ROUTE-1](../interpreter.md#routing).

**I-HUMAN-3.** On an effective `timer.fired` of `<A>/deadline-<L>`, with the task open:

- when *L* is 0 and `onTimeout` has the action `escalate`: evaluate the assignees of the escalation and check them as in I-HUMAN-1. When all are principals, emit `escalate-human-task` with the level 1 and the assignees, each once as in I-HUMAN-1, then `start-timer` for `<A>/deadline-1` with the escalation's `timeout` as its `duration`. Otherwise nothing is escalated: emit `time-out-human-task` with the level 0, then `fail-step` for attempt 1 with an error of type `expression-error` when an evaluation fails, and of type `input-invalid` when an assignee is not a principal;
- when `onTimeout` has the action `complete` and *L* is 0: evaluate the `answer` of `onTimeout`, which may hold expressions, and emit `time-out-human-task` with the level 0, then `complete-step` for attempt 1 with the value as its output or, when the evaluation fails, `fail-step` for attempt 1 with an error of type `expression-error`;
- otherwise — the action `fail`, which is the default, or the timeout of an escalation: emit `time-out-human-task` with the level *L*, then `fail-step` for attempt 1 with an error of type `timeout`, which `onError` can route ([I-ERROR-1](../interpreter.md#failure-and-onerror)).

The expressions are evaluated with the [values of the scopes](../interpreter.md#the-state-of-a-run) when the timer fires, not when the step was entered.

**I-HUMAN-4.** On `human-task.claimed` and `human-task.delegated`: emit nothing. They change who may answer, which the engine checks ([E-HIST-9](../events.md#the-history)).

**I-HUMAN-5.** When the activation is cancelled, its open task is withdrawn with `cancel-human-task` ([I-CANCEL-1](../interpreter.md#cancellation)).

**I-HUMAN-6.** A human step makes one attempt and has no step timeout: its `timeout` is that of the task ([I-TIMEOUT-1](../interpreter.md#timeouts)). Its completion is routed by [I-ROUTE-1](../interpreter.md#routing); its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

**I-HUMAN-7.** On an effective `timer.fired` of `<A>/due`, with the task open: emit `mark-human-task-overdue`. Nothing else changes: the task stays open and its timeout, if any, keeps running.

## Output

The output of a human step is the answer, valid against its form type, or the `answer` of `onTimeout` with the action `complete`.
