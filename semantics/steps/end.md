# The `end` step

An `end` step finishes its scope instance: with an output, or with a typed failure. In the graph of the process it finishes the run; in the sub-graph of a map step it finishes an item, and in the sub-graph of a parallel step a branch. It has no `next`, no retry, no timeout and no `onError`. The step reads `output` or `fail`, as [`end`](../../docs/manifests/process.md#end) defines them ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step and *X* its scope instance.

## Entry

**I-END-1.** To enter a step with `output`: evaluate it in *X*. When the evaluation succeeds, emit `schedule-step` for attempt 1 with the kind `end`, then `complete-step` for attempt 1 with the value as its output. When it fails, emit `schedule-step`, then `fail-step` for attempt 1 with an error of type `expression-error`.

**I-END-2.** To enter a step with `fail`: evaluate its `message`, a text ([I-DECIDE-8](../interpreter.md#the-contract)), and then its `payload` in *X*. Emit `schedule-step` for attempt 1 with the kind `end`, then `fail-step` for attempt 1 with an error whose `type` is the `error` of `fail`, with the `message`, within its bounds ([I-DECIDE-8](../interpreter.md#the-contract)), and the `payload` when `fail` has them. When an evaluation fails, the error of `fail-step` is of type `expression-error` instead.

## Reactions

**I-END-3.** On the `step.completed` of *A*, when *X* is running: *X* completes with its output ([I-SCOPE-1](../interpreter.md#the-end-of-a-scope-instance)). In the graph of the process, that ends the run with `complete-run`, after the output is validated against the output type of the process.

**I-END-4.** On the `step.failed` of *A*, when *X* is running: *X* fails with its error ([I-SCOPE-2](../interpreter.md#the-end-of-a-scope-instance)). In the graph of the process, that ends the run with `fail-run`.

When *X* is not running any more, or lies inside a scope instance that is not, [I-SCOPE-3](../interpreter.md#the-end-of-a-scope-instance) applies instead, and the end of *A* leads to nothing.

## Output

The output of an `end` step is the output of its scope instance.
