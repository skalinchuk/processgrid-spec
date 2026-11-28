# The `parallel` step

A `parallel` step runs several branches at once, each a sub-graph of its own, and joins them by a stated rule. The step reads `branches`, `join`, `next`, `timeout` and `onError` ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step and *A*`.`*b* the scope instance of the branch *b* ([E-ID-3](../events.md#identifiers)). The branches are taken in ascending code-point order of their names ([I-DECIDE-4](../interpreter.md#the-contract)).

## Join rules

| `join` | The step completes | The step fails |
| --- | --- | --- |
| `all` | when every branch has completed | at the first branch that fails; the others are cancelled |
| `any` | at the first branch that completes; the others are cancelled | when every branch has failed |
| `all-settled` | when every branch has completed or failed | never because of a branch |

## Entry

**I-PARALLEL-1.** To enter the step, emit, in this order: `schedule-step` for attempt 1 with the kind `parallel`; when the step has a timeout, `start-timer` for `<A>/timeout-1`; `start-parallel` with the names of the branches; then, for each branch *b*, the entry of its start step in *A*`.`*b*.

## Reactions

**I-PARALLEL-2.** When *A*`.`*b* completes with an output *o* while *A* is active:

- `all`: when every branch has completed, emit `join-parallel` and `complete-step` for attempt 1 with the output of I-PARALLEL-4.
- `any`: [Cancel](../interpreter.md#cancellation) every active activation of the other branches' scope instances, in the order of their first `step.scheduled`, with the reason `join`; emit `join-parallel`; then `complete-step` for attempt 1 with the output `{"branch": b, "output": o}`.
- `all-settled`: when every branch has ended, emit `join-parallel` and `complete-step` for attempt 1 with the output of I-PARALLEL-4.

**I-PARALLEL-3.** When *A*`.`*b* fails with an error *e* while *A* is active:

- `all`: Cancel every active activation of the other branches' scope instances, in the order of their first `step.scheduled`, with the reason `join`; emit `join-parallel`; then `fail-step` for attempt 1 with an error of type `branch-failed` whose `details.branches` is `{b: e}`.
- `any`: when every branch has now failed, emit `join-parallel` and `fail-step` for attempt 1 with an error of type `branch-failed` whose `details.branches` maps each branch to its error. Otherwise emit nothing.
- `all-settled`: when every branch has ended, emit `join-parallel` and `complete-step` for attempt 1 with the output of I-PARALLEL-4.

In every `join-parallel`, `completed`, `failed` and `cancelled` list the branches that completed, failed, and were cancelled, each in ascending code-point order.

**I-PARALLEL-4.** With `all`, the output is an object with one member per branch, its output. With `all-settled`, the member of each branch is `{"status": "completed", "output": …}` or `{"status": "failed", "error": …}`.

**I-PARALLEL-5.** On an effective `timer.fired` of `<A>/timeout-1`: Cancel every active activation of the branches' scope instances, in the order of their first `step.scheduled`, with the reason `timeout`; emit `join-parallel`; then `fail-step` for attempt 1 with an error of type `timeout`.

**I-PARALLEL-6.** A parallel step makes one attempt. Its completion is routed by [I-ROUTE-1](../interpreter.md#routing); its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

The branches share the state of the run: a set step in one branch changes the `state` that every later expression reads, in every branch, in the order of the history.
