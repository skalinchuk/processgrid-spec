# The `agent` step

An `agent` step runs an agent to completion. The input guardrails of the agent's policy check its input; then the model of the agent is called in turns, each response either giving the final output or asking for tools — skills the agent may call — whose results are given back in the next turn; the output guardrails check the final output before the step completes with it. Every model call, tool call, guardrail and approval is an event, so a run that resumes after a crash never repeats a call whose result is recorded. The step reads `uses`, `with`, `next`, `retry`, `timeout` and `onError`, as [`agent`](../../docs/manifests/process.md#agent) defines them, and of the agent `input`, `output`, `instructions`, `skills` and `policy`, as the [Agent chapter](../../docs/manifests/agent.md) defines them.

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step, *t* a turn, *i* the index of a tool call in the response of its turn, and (*c*, *j*) the guardrail with the position *j* among the guardrails of the policy whose `check` is *c* ([E-ID-6](../events.md#identifiers)).

## Entry

**I-AGENT-1.** To enter the step: evaluate the input ([I-ENTER-2](../interpreter.md#entering-a-step)). When it is valid against the input type of the pinned agent, emit `schedule-step` for attempt 1 with the kind `agent`, `uses` the pinned agent and the `input`; then, when the step has a timeout and the entry does not fail the step, `start-timer` for `<A>/timeout`; then, when the policy has a guardrail with `check: input`, the call of the guardrail (`input`, 0) by I-AGENT-14, and otherwise the first turn by I-AGENT-13. The entry fails the step when it has no input guardrail and I-AGENT-13 finds the budget reached before the first turn, as it does with a budget of 0: it is then `schedule-step` and the `fail-step` of I-AGENT-13, and no timer is started ([I-ENTER-3](../interpreter.md#entering-a-step)). When the input cannot be evaluated or is not valid, emit what I-ENTER-2 gives.

## The conversation

**I-AGENT-2.** The model call of turn *t* is given the **conversation** up to *t*: the agent's instructions; its input; the tools it may call, each a pinned skill of the agent's `skills` with its name, description and input type; the output type of the agent; and, for each earlier turn *u* in order, the response of the effective `agent.model-call-completed` of *u*, followed by the result of each tool call of *u* in the order of its index. The result of a tool call is the `output` of its `agent.tool-call-completed`, the `error` of its `agent.tool-call-failed`, or, for a refused approval, an error of type `approval-denied` with the `reason` of the refusal as its message. How the engine presents the conversation to the provider of the model is not specified.

## Turns

**I-AGENT-3.** On an effective `agent.model-call-completed` for turn *t*:

- When the event has `output`: when the output is valid against the output type of the agent, emit, when the policy has a guardrail with `check: output`, the call of the guardrail (`output`, 0) by I-AGENT-14, and otherwise `complete-step` for attempt 1 with the output. When the output is not valid, the call has failed with an error of type `output-invalid`, and I-AGENT-5 applies to it.
- When the event has `toolCalls`: when *t* is `policy.maxTurns`, emit `fail-step` for attempt 1 with an error of type `max-turns-exceeded`: the results of the tools could never reach the model. Otherwise, for each tool call in the order of its index, emit what I-AGENT-4 gives; then, when every tool call of turn *t* is resolved (I-AGENT-9), begin turn *t* + 1 by I-AGENT-13.

**I-AGENT-4.** For tool call *i* of turn *t*, let *k* be the pinned skill among the resolutions of the agent's `skills` whose name is the name of the tool call:

- when there is none: emit `reject-tool-call` with an error of type `tool-not-allowed`;
- when the arguments are not valid against the input type of *k*: emit `reject-tool-call` with an error of type `input-invalid`;
- when `policy.approvals` names one or more of the effects of *k*: emit `request-approval` with the `turn` and the `index`, `skill` *k*, `effects` those effects in ascending code-point order, and the arguments;
- otherwise: emit `call-tool` with `skill` *k*, the arguments and the idempotency key `<run>/<A>/tool-<t>.<i>`.

**I-AGENT-5.** On an effective `agent.model-call-failed` for turn *t* and attempt *n* with an error *e*, and for an output that I-AGENT-3 found not valid: when the step's `retry` retries attempt *n* with *e* ([I-RETRY-2](../interpreter.md#retry)), emit `schedule-retry` for attempt *n* + 1 with `turn` *t*, the delay *d*(*n*) of [I-RETRY-3](../interpreter.md#retry) and the timer `<A>/model-<t>/retry-<n+1>`; otherwise emit `fail-step` for attempt 1 with *e*.

**I-AGENT-6.** On an effective `timer.fired` of `<A>/model-<t>/retry-<k>`: call the model for turn *t*, attempt *k*, by I-AGENT-13.

**I-AGENT-7.** On an effective `agent.approval-granted`: for a tool call, emit `call-tool` with the skill and the arguments of its `agent.approval-requested` and the idempotency key `<run>/<A>/tool-<t>.<i>`; for a guardrail (*c*, *j*), emit `call-guardrail` with the skill and the value of its `agent.approval-requested` and the idempotency key `<run>/<A>/guardrail-<c>-<j>`.

**I-AGENT-8.** On an effective `agent.approval-denied` for a guardrail: emit `fail-step` for attempt 1 with an error of type `approval-denied`, with the `reason` of the refusal as its message: a guardrail that cannot run is never skipped. On an effective `agent.approval-denied` for a tool call of turn *t*, and on an effective `agent.tool-call-completed` or `agent.tool-call-failed` recorded from outside for turn *t*: when every tool call of turn *t* is now resolved, begin turn *t* + 1 by I-AGENT-13. A refused tool call is not made; its result for the model is the refusal (I-AGENT-2).

**I-AGENT-9.** A tool call is **resolved** when it has an `agent.tool-call-completed`, an `agent.tool-call-failed` — from an executor or from `reject-tool-call` — or an `agent.approval-denied`. A tool call that waits for an approval, or for its result, is not resolved. The tool calls of one turn are made concurrently; the next turn begins when all of them are resolved.

**I-AGENT-13.** To call the model for turn *t*, attempt *k* — the first attempt of a new turn, or a retry — the interpreter checks the policy first:

- when *t* is greater than `policy.maxTurns`: emit `fail-step` for attempt 1 with an error of type `max-turns-exceeded`;
- when `policy.budget.tokens` is given and the sum of `inputTokens` and `outputTokens` over every effective `agent.model-call-completed` of *A* has reached it, or `policy.budget.cost` is given and the sum of the `amount` of the `cost` of those calls has reached its `amount`: emit `fail-step` for attempt 1 with an error of type `budget-exceeded`;
- otherwise: emit `call-model` for turn *t*, attempt *k*, with the idempotency key `<run>/<A>/model-<t>`.

A single call can take the run beyond its budget, because its usage is known only when it ends; the budget stops the next call.

## Guardrails

**I-AGENT-14.** To call the guardrail (*c*, *j*), whose skill is the pinned skill of its `uses`, with the value *v* — the input of the agent for `input`, the output of the model for `output`: when `policy.approvals` names one or more of the effects of that skill, emit `request-approval` with `guardrail` (*c*, *j*), the skill, those effects in ascending code-point order, and *v* as the arguments; otherwise emit `call-guardrail` with `guardrail` (*c*, *j*), the skill, *v* as the `value` and the idempotency key `<run>/<A>/guardrail-<c>-<j>`.

**I-AGENT-15.** On an effective `agent.guardrail-completed` for the guardrail (*c*, *j*):

- when the verdict does not pass: emit `fail-step` for attempt 1 with an error of type `guardrail-failed`, with the `reason` of the verdict as its message when it has one, within the bounds of a message ([I-DECIDE-8](../interpreter.md#the-contract)), and the payload `{"guardrail": {"check": c, "index": j}}`, with the `reason`, unchanged, beside `guardrail` when the verdict has one;
- when it passes and the policy has a guardrail (*c*, *j* + 1): call it by I-AGENT-14 with the same value;
- when it passes and it is the last guardrail of *c*: for `input`, begin turn 1 by I-AGENT-13; for `output`, emit `complete-step` for attempt 1 with the output the guardrails checked.

The guardrails of one `check` run in the order of the policy, one at a time, and the step fails on the first verdict that does not pass.

**I-AGENT-16.** On an effective `agent.guardrail-failed`: emit `fail-step` for attempt 1 with its error. A guardrail is not retried.

## Timeout, failure and resumption

**I-AGENT-10.** On an effective `timer.fired` of `<A>/timeout`: when *A* waits for a retry of a model call, emit `cancel-timer` for its retry timer. [I-TIMEOUT-2](../interpreter.md#timeouts) then emits `fail-step` with `timeout`. The engine abandons the calls, guardrails and approvals that are outstanding.

**I-AGENT-11.** An agent step makes one attempt: a `step.failed` of it is final ([I-RETRY-1](../interpreter.md#retry)) and is handled by [I-ERROR-1](../interpreter.md#failure-and-onerror). Its `step.completed` is routed by [I-ROUTE-1](../interpreter.md#routing). The failures of the policy are `max-turns-exceeded`, `budget-exceeded`, `guardrail-failed` and, for a guardrail, `approval-denied` ([core error types](../events.md#errors)).

**I-AGENT-12.** The interpreter emits `call-model` for a turn and an attempt, and `call-tool`, `call-guardrail` or `request-approval` for a call, at most once in a run, each in the reaction to the event that makes it due. After a restart, the engine delivers again the calls that are outstanding, with the same idempotency keys ([C-APPLY-8](../commands.md#delivering-and-keeping-invocations)), and MUST NOT deliver again a call whose result is recorded. A resumed agent therefore continues at the call it was waiting for.

## Output

The output of the step is the final output of the model, valid against the output type of the agent and passed by every output guardrail.

## Example

The turns of `classify#1`, an agent that may call `lookup-reference-spectrum` and `notify-submitter`, whose policy has one input guardrail and requires an approval for `message.send`:

```text
agent.guardrail-requested    input 0
agent.guardrail-completed    input 0: pass                                       (from outside)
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
