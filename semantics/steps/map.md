# The `map` step

A `map` step runs its body, a sub-graph, once for each item of a list — at most `concurrency` items at once, or all of them when `concurrency` is `unbounded` — and completes with the list of the items' results. When an item fails, the items still running are cancelled and the step fails with that failure. The step reads `items`, `as`, `concurrency`, `body`, `next`, `timeout` and `onError`, as [`map`](../../docs/manifests/process.md#map) defines them.

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step, *N* the number of items, and *A*`[`*i*`]` the scope instance of the item with index *i* ([E-ID-3](../events.md#identifiers)), in which the body runs.

## Entry

**I-MAP-1.** To enter the step: evaluate `items`. When the evaluation fails, emit `schedule-step` for attempt 1 with the kind `map`, then `fail-step` with an error of type `expression-error`. Otherwise emit, in this order:

1. `schedule-step` for attempt 1 with the kind `map`;
2. when the step has a timeout and *N* is not 0, `start-timer` for `<A>/timeout`;
3. `start-map` with the `items`, and with `concurrency` unless it is `unbounded`;
4. when *N* is 0: `join-map` with every count 0, then `complete-step` for attempt 1 with the output `[]`, so that the entry completes the step at once and starts no timer ([I-ENTER-3](../interpreter.md#entering-a-step));
5. otherwise, for each index *i* from 0 to *k* − 1, where *k* is *N* when `concurrency` is `unbounded` and the lesser of *N* and `concurrency` otherwise: the entry of the body's `start` step in *A*`[`*i*`]`.

**I-MAP-2.** Inside *A*`[`*i*`]`, the scope named by `as`, by default `item`, is the item with index *i* ([I-STATE-8](../interpreter.md#the-state-of-a-run)), and `steps` holds the steps of that iteration and of the graphs that enclose it. An item is **started** when the body's `start` step is entered in its scope instance, and has **ended** when its scope instance completes, fails or is cancelled ([I-STATE-3](../interpreter.md#the-state-of-a-run)); an item whose end is still in the queue has not ended.

## Reactions

**I-MAP-3.** When *A*`[`*i*`]` completes with an output: when an item has not been started, enter the body's `start` step in the scope instance of the lowest index not yet started. Then, when every item has completed, emit `join-map` with the counts of I-MAP-7 and `complete-step` for attempt 1 with the output of I-MAP-5.

**I-MAP-4.** When *A*`[`*i*`]` fails with an error *e*: [Cancel](../interpreter.md#cancellation) every active activation of the other items' scope instances, in the order of their first `step.scheduled`, with the reason `join`; emit `join-map` with the counts of I-MAP-7; then emit `fail-step` for attempt 1 with *e*, unchanged. Items that were not started are never started.

**I-MAP-5.** The output of the step is the list of the outputs of the items, in the order of their indexes.

**I-MAP-6.** On an effective `timer.fired` of `<A>/timeout`: Cancel every active activation of the items' scope instances, in the order of their first `step.scheduled`, with the reason `timeout`; emit `join-map` with the counts of I-MAP-7. [I-TIMEOUT-2](../interpreter.md#timeouts) then emits `fail-step` with `timeout`.

**I-MAP-7.** In `join-map`, `completed` is the number of items that completed, `failed` the number that failed, and `cancelled` the number of the others — cancelled, their end still in the queue, or never started — so that the three add up to *N*.

**I-MAP-8.** A map step makes one attempt. Its completion is routed by [I-ROUTE-1](../interpreter.md#routing); its failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

## Concurrency

The items of a map step run independently of each other: each item's scope instance proceeds as its own events arrive. With a `concurrency` of *c*, at most *c* items have been started and not ended at any time, and a new item is started, in the order of the indexes, each time one completes. The order in which items end is the order of the history and is not otherwise defined.
