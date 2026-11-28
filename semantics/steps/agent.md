# The `agent` step

An `agent` step runs an agent to completion: the model of the agent is called in turns, each response either gives the final output or asks for tools — skills the agent may call — and the results of the tools are given back in the next turn. Every model call and every tool call is an event, so a run that resumes after a crash never repeats a call whose result is recorded. The step reads `uses`, `with`, `next`, `retry`, `timeout` and `onError`, and of the agent `input`, `output`, `instructions`, `skills` and `policy` ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step, *t* a turn and *i* the index of a tool call in the response of its turn ([E-ID-6](../events.md#identifiers)).

## Entry

**I-AGENT-1.** To enter the step: evaluate the input ([I-ENTER-2](../interpreter.md#entering-a-step)). When it is valid against the input type of the pinned agent, emit `schedule-step` for attempt 1 with the kind `agent`, `uses` the pinned agent and the `input`; then, when the step has a timeout, `start-timer` for `<A>/timeout-1`; then `call-model` for turn 1, attempt 1, with the idempotency key `<run>/<A>/model-1`. Otherwise emit what I-ENTER-2 gives.

## The conversation

**I-AGENT-2.** The model call of turn *t* is given the **conversation** up to *t*: the agent's instructions; its input; the tools it may call, each a pinned skill of the agent's `skills` with its name, description and input type; the output type of the agent; and, for each earlier turn *u* in order, the response of the effective `agent.model-call-completed` of *u*, followed by the result of each tool call of *u* in the order of its index. The result of a tool call is the `output` of its `agent.tool-call-completed`, the `error` of its `agent.tool-call-failed`, or, for a refused approval, an error of type `approval-denied` with the reason of the refusal. How the engine presents the conversation to the provider of the model is not specified.

## Reactions

**I-AGENT-3.** On an effective `agent.model-call-completed` for turn *t*:

1. **Budget.** When the agent's policy has a token budget and the sum of `inputTokens` and `outputTokens` over every effective `agent.model-call-completed` of *A* is greater than it, or has a cost budget and the sum of `cost` is greater than it: emit `fail-step` for attempt 1 with an error of type `budget-exceeded`, and nothing else.
2. **Final output.** When the event has `output`: when the output is valid against the output type of the agent, emit `complete-step` for attempt 1 with it; otherwise the call has failed with an error of type `output-invalid`, and I-AGENT-5 applies to it.
3. **Tool calls.** When the event has `toolCalls`: when the policy has `maxTurns` and *t* is not less than it, emit `fail-step` for attempt 1 with an error of type `max-turns-exceeded`. Otherwise, for each tool call in the order of its index, emit what I-AGENT-4 gives; then, when every tool call of turn *t* is resolved (I-AGENT-9), emit `call-model` for turn *t* + 1, attempt 1.

**I-AGENT-4.** For tool call *i* of turn *t*, let *k* be the pinned skill among the resolutions of the agent's `skills` whose name is the name of the tool call:

- when there is none: emit `reject-tool-call` with an error of type `tool-not-allowed`;
- when the arguments are not valid against the input type of *k*: emit `reject-tool-call` with an error of type `input-invalid`;
- when the agent's policy requires an approval for one or more of the effects of *k*: emit `request-approval` with `skill` *k*, `effects` those effects in ascending code-point order, and the arguments;
- otherwise: emit `call-tool` with `skill` *k*, the arguments and the idempotency key `<run>/<A>/tool-<t>.<i>`.

**I-AGENT-5.** On an effective `agent.model-call-failed` for turn *t* and attempt *n* with an error *e*, and for an output that I-AGENT-3 found not valid: when the step's retry policy retries attempt *n* with *e* ([I-RETRY-2](../interpreter.md#retry)), emit `schedule-retry` for attempt *n* + 1 with `turn` *t*, the delay *d*(*n*) of [I-RETRY-3](../interpreter.md#retry) and the timer `<A>/model-<t>/retry-<n+1>`; otherwise emit `fail-step` for attempt 1 with *e*.

**I-AGENT-6.** On an effective `timer.fired` of `<A>/model-<t>/retry-<k>`: emit `call-model` for turn *t*, attempt *k*, with the idempotency key `<run>/<A>/model-<t>`.

**I-AGENT-7.** On an effective `agent.approval-granted` for tool call *i* of turn *t*: emit `call-tool` with the skill and the arguments of its `agent.approval-requested` and the idempotency key `<run>/<A>/tool-<t>.<i>`.

**I-AGENT-8.** On an effective `agent.approval-denied`, and on an effective `agent.tool-call-completed` or `agent.tool-call-failed` recorded from outside, for turn *t*: when every tool call of turn *t* is now resolved, emit `call-model` for turn *t* + 1, attempt 1, with the idempotency key `<run>/<A>/model-<t+1>`.

**I-AGENT-9.** A tool call is **resolved** when it has an `agent.tool-call-completed`, an `agent.tool-call-failed` — from an executor or from `reject-tool-call` — or an `agent.approval-denied`. A tool call that waits for an approval, or for its result, is not resolved. The tool calls of one turn are made concurrently; the next turn begins when all of them are resolved.

**I-AGENT-10.** On an effective `timer.fired` of `<A>/timeout-1`: emit `fail-step` for attempt 1 with an error of type `timeout`. The engine abandons the calls and approvals that are outstanding.

**I-AGENT-11.** An agent step makes one attempt: a `step.failed` of it is final ([I-RETRY-1](../interpreter.md#retry)) and is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror). Its `step.completed` is routed by [I-ROUTE-1](../interpreter.md#routing).

**I-AGENT-12.** The interpreter emits `call-model` for a turn and an attempt, and `call-tool` or `request-approval` for a tool call, at most once in a run, each in the reaction to the event that makes it due. After a restart, the engine delivers again the calls that are outstanding, with the same idempotency keys ([C-APPLY-8](../commands.md#delivering-and-keeping-invocations)), and MUST NOT deliver again a call whose result is recorded. A resumed agent therefore continues at the call it was waiting for.

## Output

The output of the step is the final output of the model, valid against the output type of the agent.

## Example

The turns of `classify#1`, an agent that may call `lookup-reference-spectrum` and `notify-submitter`, whose policy requires an approval for `message.send`:

```text
agent.model-call-requested   turn 1, attempt 1
agent.model-call-completed   turn 1: toolCalls [lookup-reference-spectrum]       (from outside)
agent.tool-call-requested    turn 1, index 0
agent.tool-call-completed    turn 1, index 0                                     (from outside)
agent.model-call-requested   turn 2, attempt 1
agent.model-call-completed   turn 2: toolCalls [notify-submitter]                (from outside)
agent.approval-requested     turn 2, index 0, effects [message.send]
agent.approval-denied        turn 2, index 0                                     (from outside)
agent.model-call-requested   turn 3, attempt 1
agent.model-call-completed   turn 3: output                                      (from outside)
step.completed               classify#1
```
