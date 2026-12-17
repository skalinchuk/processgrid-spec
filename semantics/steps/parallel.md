# The `parallel` step

A `parallel` step runs two or more branches at once, each a sub-graph of its own, and joins them by its `join`. The step reads `branches`, `join`, `next`, `timeout` and `onError`, as [`parallel`](../../docs/manifests/process.md#parallel) defines them.

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step and *A*`.`*b* the scope instance of the branch *b* ([E-ID-3](../events.md#identifiers)). The branches are taken in ascending code-point order of their names ([I-DECIDE-4](../interpreter.md#the-contract)).

## Joins

| `join` | The step completes | The step fails |
| --- | --- | --- |
| `all`, the default | when every branch has completed, with an object that holds the output of each branch under its name | at the first branch that fails, with its failure; the others are cancelled |
| `first` | when the first branch completes, with `{"branch": <name>, "output": <its output>}`; the others are cancelled | when every branch has failed, with the failure of the last branch to fail |

With `first`, a branch that fails does not end the step while another branch still runs: the first branch to complete successfully wins.

## Entry

**I-PARALLEL-1.** To enter the step, emit, in this order: `schedule-step` for attempt 1 with the kind `parallel`; when the step has a timeout, `start-timer` for `<A>/timeout`; `start-parallel` with the names of the branches; then, for each branch *b*, the entry of its `start` step in *A*`.`*b*.

## Reactions

**I-PARALLEL-2.** When *A*`.`*b* completes with an output *o*:

- `all`: when every branch has completed, emit `join-parallel` and `complete-step` for attempt 1 with the object that maps each branch to its output.
- `first`: [Cancel](../interpreter.md#cancellation) every active activation of the other branches' scope instances, in the order of their first `step.scheduled`, with the reason `join`; emit `join-parallel`; then `complete-step` for attempt 1 with the output `{"branch": b, "output": o}`.

**I-PARALLEL-3.** When *A*`.`*b* fails with an error *e*:

- `all`: Cancel every active activation of the other branches' scope instances, in the order of their first `step.scheduled`, with the reason `join`; emit `join-parallel`; then `fail-step` for attempt 1 with *e*, unchanged.
- `first`: when every branch has now failed, emit `join-parallel` and `fail-step` for attempt 1 with *e*, the failure of this last branch. Otherwise emit nothing.

**I-PARALLEL-4.** In every `join-parallel`, `join` is the step's join, and `completed` and `failed` list the branches that completed and that failed ([I-STATE-3](../interpreter.md#the-state-of-a-run)), and `cancelled` every other branch, one whose end is still in the queue included, so that each branch is in exactly one of the three; each list is in ascending code-point order.

**I-PARALLEL-5.** On an effective `timer.fired` of `<A>/timeout`: Cancel every active activation of the branches' scope instances, in the order of their first `step.scheduled`, with the reason `timeout`; emit `join-parallel`. [I-TIMEOUT-2](../interpreter.md#timeouts) then emits `fail-step` with `timeout`.

**I-PARALLEL-6.** A parallel step makes one attempt. Its completion is routed by [I-ROUTE-1](../interpreter.md#routing); its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

Several branches can reach their end in one reaction, for example all of them in the entry. A branch completes or fails when the interpreter reacts to the event that ends it, so the branches end in the order of these events: with `all`, the join happens in the reaction to the last branch to complete; with `first`, the first end that is a completion wins, and the failure that the step takes when every branch fails is that of the last. The end of a branch that is still in the queue at the join leads to nothing ([I-SCOPE-3](../interpreter.md#the-end-of-a-scope-instance)).

The branches share the state of the run: a set step in one branch changes the `state` that every later expression reads, in every branch, in the order of the history.

## Possible additions

Two joins are not part of this version: one that waits for every branch and completes with the output or the failure of each (`all-settled`), and one that ends with the first branch to end, whether it completed or failed (`any`).
