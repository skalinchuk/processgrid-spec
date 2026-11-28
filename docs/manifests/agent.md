# Agent

An `Agent` is an AI model configured with instructions, a typed input and output, an allowlist of the skills it may call, and a policy. A run of an agent is a sequence of turns: in each, the model is called, and it either calls skills from its allowlist, whose outputs it is given in the next turn, or finishes with an output of the output type. The engine bounds the run by the policy, inserts the approvals the policy requires and runs the guardrails.

The schema is [`schemas/agent.schema.json`](../../schemas/agent.schema.json). The chapter builds on the [shared definitions](common.md) and on the chapter on [skills](skill.md), and is normative: the key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

How the turns of a run are recorded and resumed, and the failures a run can end with, are defined by the execution semantics ([the `agent` step](../../semantics/steps/agent.md)). Examples are in [`examples/valid/agent/`](../../examples/valid/agent) and [`examples/invalid/agent/`](../../examples/invalid/agent).

## Contents

- [The manifest](#the-manifest)
- [Model and instructions](#model-and-instructions)
- [Input and output](#input-and-output)
- [Skills](#skills)
- [Policy](#policy)
- [An agent as a skill](#an-agent-as-a-skill)
- [Static rules](#static-rules)

## The manifest

```yaml
apiVersion: processgrid/v1alpha1
kind: Agent
metadata:
  name: sample-triage
  version: 1.0.0
spec:
  description: Decides which analyses a received sample needs, books the instruments and returns the plan.
  model:
    connection: assistant-model
    parameters:
      temperature: 0.2
  instructions:
    file: prompts/sample-triage.md
  input:
    $ref: types/triage.schema.json#/$defs/ReceivedSample
  output:
    $ref: types/triage.schema.json#/$defs/TriagePlan
  skills:
    - classify-sample@^2
    - weigh-sample@~1.2
    - book-centrifuge@>=1.0.0 <2
  policy:
    maxTurns: 12
    budget:
      cost:
        amount: 150
        currency: EUR
      tokens: 200000
    approvals:
      - effect: lab-instruments/centrifuge.start
    guardrails:
      - uses: screen-personal-data@^1
        check: input
      - uses: check-triage-plan@^1.1
        check: output
```

An agent is a versioned kind: its `metadata` is [versioned metadata](common.md#metadata).

| Member of `spec` | Required | Meaning |
| --- | --- | --- |
| `description` | yes | What the agent does and what it returns, as the `description` of a skill: a non-empty string of at most 4096 characters. |
| `model` | yes | The [model](skill.md#models) the agent runs on. |
| `instructions` | yes | What the model is told to do: a non-empty string, or a [file reference](common.md#file-references). |
| `input` | no | The [type](common.md#types) of the input. |
| `output` | yes | The type of the output. |
| `skills` | no | The skills the model may call, as references `name@range`, each at most once. |
| `policy` | yes | The limits and checks of every run. |

## Model and instructions

`model` names the model in the form that a prompt skill uses too ([Models](skill.md#models)): `model.connection` is the local name of a connection of the type `model-provider`, and `model.parameters` the closed set of parameters of every call. An agent has no `connections` map: the type of its one connection is always `model-provider`, and the local name is bound to a `Connection` manifest where the agent is used, as the connections of a skill are.

`instructions` are literal text, Markdown by convention, written inline or kept in a file of the package that MUST be UTF-8 text. They are not a manifest string: `${` in them is ordinary text, and they have no placeholders. What the model is given in each turn — the instructions, the input, the descriptions and types of the skills, their outputs — is defined by the execution semantics.

## Input and output

`input` and `output` are type positions. An agent whose `input` is left out takes no input: its input type is the closed, empty object, as for a [skill](skill.md#input-and-output). Every agent has an output type. A run finishes when the model returns a value that is valid against the output type; an engine MUST validate it, and MUST NOT return a value that is not valid as the output of the agent.

## Skills

`skills` is an allowlist. The model of the agent MAY call the skills it lists and no other, and an engine MUST refuse a call of any other skill, whatever the model asks for. A skill that is left out of the list cannot be reached through the input or the instructions. Each entry is a [reference](common.md#references-to-manifests) with a version range; a reference without a range is rejected by the schema. An agent or a process MAY be listed in place of a skill ([Agents and processes as skills](skill.md#agents-and-processes-as-skills)). An agent without skills only calls its model.

## Policy

The policy bounds and checks every run of the agent. It is applied by the engine; the model, the input and the instructions cannot change it or skip any part of it.

| Member of `policy` | Required | Meaning |
| --- | --- | --- |
| `maxTurns` | yes | The largest number of turns of one run, an integer of at least 1. |
| `budget` | no | Limits on the cost and the tokens of one run. |
| `approvals` | no | Effects whose skills need a person's approval for each call. |
| `guardrails` | no | Skills that check the input or the output. |

### Turns

A turn is one call of the model. `maxTurns` is required, so that every run of an agent ends. An engine MUST NOT start a turn after `maxTurns` turns of the run; a run that would need another turn fails.

### Budget

| Member of `budget` | Meaning |
| --- | --- |
| `cost` | The largest cost of the model calls of one run, an [amount of money](common.md#amounts-of-money): an integer number of minor units of a currency, with the currency beside it. `{amount: 150, currency: EUR}` is 1.50 euros. |
| `tokens` | The largest number of tokens of one run: the input tokens and the output tokens of every model call, added up, as the provider counts them. A non-negative integer. |

Each limit is optional and both are non-negative. The cost of a call is what the engine accounts for it from the usage the provider reports; the specification does not define prices. An engine MUST NOT start a model call once the cost or the tokens of the run have reached their limit, and the run then fails. A single call can take a run beyond its limit, because the usage of a call is known only when it ends; the limit stops the next call.

### Approvals

Each entry of `approvals` names an [effect](common.md#effects). Before the engine makes a call, requested by the model, of a skill whose effects include a named effect, it MUST obtain the approval of a person, and it MUST make the call only if the person approves it. For an agent or a process called as a skill, its effects are those it has as a skill.

- The approval is inserted by the engine at run time, as a task for a person; the manifest of the skill does not ask for it and cannot avoid it.
- No part of the manifest, the input or the output of the model can skip, pre-approve or answer the approval. An engine MUST NOT offer a way of running the agent without it.
- A call that a person refuses is not made. What the model is told of a refusal, and how the task of the approval is assigned, recorded and timed out, are defined by the execution semantics.

The schema checks that every effect has the form of an effect name; an approval names each effect at most once.

### Guardrails

A guardrail is a skill that checks a value of the agent and returns a verdict:

| Member | Required | Meaning |
| --- | --- | --- |
| `uses` | yes | The skill, as a reference `name@range`. |
| `check` | yes | `input`: the guardrail is called with the input of the agent, before the first turn. `output`: it is called with the output of the agent, after the model has returned it and it has been validated, before it is returned. |

The output of a guardrail is a **verdict**, a value of the type

```yaml
type: object
properties:
  pass:
    type: boolean
  reason:
    type: string
required:
  - pass
additionalProperties: false
```

When a verdict has `pass: false`, the run fails, with `reason` when the verdict has one; the output of the agent is not returned. The guardrails of one `check` run in the order in which they are listed, and a run fails on the first verdict that does not pass. Guardrails are called by the engine, not by the model, and need not be in `skills`; the approvals of the policy apply to them as well.

## An agent as a skill

Where a reference to a skill resolves to an agent, the agent is called as a skill whose input type and output type are those of the agent. Its effects as a skill are `model.invoke`, together with every effect of the skills in `skills` and of the guardrails.

## Static rules

These rules are beyond what the schema checks. They are checked before anything runs, and a violation is a diagnostic of the area `V`; the codes are assigned by the chapter on static validation.

- The connection bound to `model.connection` MUST be of the type `model-provider`.
- Every reference in `skills` MUST resolve to exactly one manifest that is a `Skill`, an `Agent` or a `Process`, by the rule for skills ([Static rules of skills](skill.md#static-rules)).
- A name MUST NOT appear in more than one entry of `skills`, whatever the ranges.
- An agent MUST NOT be reachable from itself: not among its own skills or guardrails, nor through the skills, agents and processes they call.
- Every effect named in `approvals` MUST be a core effect or an effect declared by a package available to the agent ([Effects](common.md#effects)). An effect that none of the skills in `skills` has is a warning.
- Every guardrail MUST resolve as a reference to a skill does. The input type of a guardrail with `check: input` MUST accept the input type of the agent, and that of a guardrail with `check: output` the output type of the agent, by the [assignability](../../profiles/json-schema-profile.md#assignability) of the type profile; the output type of every guardrail MUST be assignable to the verdict type.
- An engine that cannot account cost in the currency of `budget.cost` MUST reject the agent before it runs.
- Instructions given as a file reference MUST refer to a file that is UTF-8 text, by the rules of [File references](common.md#file-references).
