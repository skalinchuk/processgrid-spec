# The `branch` step

A `branch` step routes: it evaluates the conditions of its cases in order and continues at the step of the first case that holds, or at its default. It does nothing else and completes in the reaction in which it is entered. The step reads `cases`, each with `when` and `next`, and `default`, as [`branch`](../../docs/manifests/process.md#branch) defines them ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step.

## Entry

**I-BRANCH-1.** To enter the step: evaluate the `when` of each case in the order of the cases, until one is `true`. The **target** is the `next` of that case, or the `default` when no case is `true`. Emit `schedule-step` for attempt 1 with the kind `branch`; then `complete-step` for attempt 1 without `output` and with the target as `next`.

**I-BRANCH-2.** When the evaluation of a `when` fails, the later cases are not evaluated. Emit `schedule-step` for attempt 1 with the kind `branch`; then `fail-step` for attempt 1 with an error of type `expression-error`. A branch step has no `onError`, so its scope instance fails ([I-ERROR-1](../interpreter.md#failure-and-onerror)).

## Reactions

**I-BRANCH-3.** The `step.completed` of the step is routed by [I-ROUTE-1](../interpreter.md#routing) to the `next` it records. The conditions are evaluated once, at the entry: the recorded target stays the decision even when the values the conditions read change later.

## Output

A branch step has no output, and its identifier has no entry in the scope `steps`.
