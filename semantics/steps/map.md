# The `map` step

A `map` step runs its sub-graph once for each item of a list — at most a stated number of items at once, or all at once when it is explicitly unbounded — and joins the results. The step reads `items`, `concurrency` or `unbounded`, `start`, `steps`, `join`, `next`, `timeout` and `onError` ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step, *N* the number of items, and *A*`[`*i*`]` the scope instance of the item with index *i* ([E-ID-3](../events.md#identifiers)).

## Entry

**I-MAP-1.** To enter the step: evaluate `items`. When the evaluation fails, emit `schedule-step` for attempt 1 with the kind `map`, then `fail-step` with an error of type `expression-error`. Otherwise emit, in this order:

1. `schedule-step` for attempt 1 with the kind `map`;
2. when the step has a timeout, `start-timer` for `<A>/timeout-1`;
3. `start-map` with the `items`, and `concurrency` unless the step is unbounded;
4. when *N* is 0: `join-map` with every count 0, then `complete-step` for attempt 1 with the output `[]`;
5. otherwise, for each index *i* from 0 to *k* − 1, where *k* is *N* for an unbounded step and the lesser of *N* and `concurrency` otherwise: the entry of the sub-graph's start step in *A*`[`*i*`]`.

**I-MAP-2.** Inside *A*`[`*i*`]`, the scope `item` is the item with index *i* ([I-STATE-8](../interpreter.md#the-state-of-a-run)). An item is **started** when the start step is entered in its scope instance, and has **ended** when its scope instance completes, fails or is cancelled.

## Reactions

**I-MAP-3.** When *A*`[`*i*`]` completes with an output, and when, with the join `all-settled`, it fails, while *A* is active: when an item has not been started, enter the start step in the scope instance of the lowest index not yet started. Then, when every item has ended, emit `join-map` with the counts of I-MAP-7 and `complete-step` for attempt 1 with the output of I-MAP-5.

**I-MAP-4.** When *A*`[`*i*`]` fails with an error *e* while *A* is active and the join is `all`: [Cancel](../interpreter.md#cancellation) every active activation of the other items' scope instances, in the order of their first `step.scheduled`, with the reason `join`; emit `join-map` with the counts of I-MAP-7; then emit `fail-step` for attempt 1 with an error of type `item-failed` whose `details` are `index` *i* and `error` *e*. Items that were not started are never started.

**I-MAP-5.** The output of the step lists one entry per item, in the order of the indexes. With the join `all`, the entry is the item's output. With `all-settled`, the entry is `{"status": "completed", "output": …}` for an item that completed and `{"status": "failed", "error": …}` for one that failed.

**I-MAP-6.** On an effective `timer.fired` of `<A>/timeout-1`: Cancel every active activation of the items' scope instances, in the order of their first `step.scheduled`, with the reason `timeout`; emit `join-map` with the counts of I-MAP-7; then emit `fail-step` for attempt 1 with an error of type `timeout`.

**I-MAP-7.** In `join-map`, `completed` is the number of items that completed, `failed` the number that failed, and `cancelled` the number of the others — cancelled, or never started — so that the three add up to *N*.

**I-MAP-8.** A map step makes one attempt. Its completion is routed by [I-ROUTE-1](../interpreter.md#routing); its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

## Concurrency

The items of a map step run independently of each other: each item's scope instance proceeds as its own events arrive. With a `concurrency` of *c*, at most *c* items have been started and not ended at any time, and a new item is started, in the order of the indexes, each time one ends. The order in which items end is the order of the history and is not otherwise defined.
