# The `set` step

A `set` step transforms the state of the run by expressions, and does nothing else. It completes in the reaction in which it is entered. The step reads `assign` and `next`, as [`set`](../../docs/manifests/process.md#set) defines them ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step.

## Entry

**I-SET-1.** To enter the step: evaluate the expression of every assignment in the scope instance of *A*, in ascending code-point order of the members they assign, every one with the state as it is before the step. The **new state** is the state before the step with each assigned member set to the value of its expression: a member that the state has is replaced, one it does not have is added. An assignment whose value is absent, a plain path that reads a field which is not there ([Plain paths](../../profiles/expression-cel.md#plain-paths)), is as if it had not been written: the member keeps the value it had, or stays missing. When the new state is valid against the state type of the process, emit `schedule-step` for attempt 1 with the kind `set`, then `complete-step` for attempt 1 without `output` and with the new state as `state`.

**I-SET-2.** When the evaluation of an assignment fails, emit `schedule-step`, then `fail-step` for attempt 1 with an error of type `expression-error`; when the new state is not valid against the state type, the same with `state-invalid`. The state does not change.

## Reactions

**I-SET-3.** The new state takes effect with the `step.completed` that records it: every expression evaluated after it, in every scope instance, reads it ([I-STATE-8](../interpreter.md#the-state-of-a-run)). When set steps in several branches or items change the state, each sees the state left by the one before it in the history. The completion is routed by [I-ROUTE-1](../interpreter.md#routing); a failure is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

## Output

A set step has no output, and its identifier has no entry in the scope `steps`.
