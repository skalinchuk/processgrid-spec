# Semantics

The execution semantics: what it means to run a process. A schema says which manifests are well-formed; the semantics say what an engine MUST do with them. This directory is normative and uses the BCP 14 key words.

## Contents

| File | Contents |
| --- | --- |
| [`events.md`](events.md) | The history of a run: ordering, identifiers, the idempotency key, redaction, typed errors, and every event type. Schemas: [`schemas/semantics/event.schema.json`](../schemas/semantics/event.schema.json), and [`schemas/common/run.schema.json`](../schemas/common/run.schema.json) for the identifiers and other values that events and commands share. |
| [`commands.md`](commands.md) | How an engine applies commands, delivers invocations and creates child runs, and every command type. Schema: [`schemas/semantics/command.schema.json`](../schemas/semantics/command.schema.json). |
| [`interpreter.md`](interpreter.md) | The contract `decide(manifests, history) → commands`, determinism, reactions, the state of a run, and the rules every step shares: run start, entry, routing, retry, timeouts, failure and `onError`, suspension, cancellation and the end of a run. |
| [`steps/`](steps/) | The rules of each step kind: [`skill`](steps/skill.md), [`agent`](steps/agent.md), [`branch`](steps/branch.md), [`map`](steps/map.md), [`parallel`](steps/parallel.md), [`subprocess`](steps/subprocess.md), [`wait`](steps/wait.md), [`human`](steps/human.md), [`set`](steps/set.md), [`end`](steps/end.md). |
| [`host/`](host/) | The rules of a host, the program that runs an engine as a service: [trigger dispatch](host/triggers.md), when a trigger fires and what run it starts, the [version lifecycle and promotion](host/lifecycle.md), how versions are applied, move through their states and reach the channels of environments through the gates of their policies, [requests](host/requests.md), how a request to the control API is read where the contract leaves a choice and which error answers a request that breaks two rules, [evaluation](host/evaluation.md), how a suite is run, scored and judged and what its score record holds, and [canaries and shadow runs](host/rollouts.md), how the runs of a channel are assigned to its canary, how a canary is promoted or aborted, and how a shadow version runs on live inputs with its effects suppressed, and [drift](host/drift.md), how a version a channel points to is watched on its live runs against its release baseline and when the host records the event `drift.breached`. Schema of that event: [`schemas/semantics/host-event.schema.json`](../schemas/semantics/host-event.schema.json). |

Examples of events and commands are in [`examples/valid/event/`](../examples/valid/event) and [`examples/valid/command/`](../examples/valid/command), one per type.

## Rule identifiers

Every requirement of the semantics has an identifier, so that a conformance case can name the rules it exercises in its `rules`: a decide case the rules of the interpreter, an http case the rules of the host, and an eval case the rules of evaluation and of drift. An identifier is written `<chapter>-<area>-<number>`:

- `<chapter>` is `E` for [events.md](events.md), `C` for [commands.md](commands.md), `I` for [interpreter.md](interpreter.md) and the chapters in [`steps/`](steps/), and `H` for the chapters of the host in [`host/`](host/);
- `<area>` is an upper-case word that names a section or a step kind;
- `<number>` counts the rules of the area from 1.

| Identifier | Area | Defined in |
| --- | --- | --- |
| `E-HIST-n` | the history | [events.md](events.md#the-history) |
| `E-ORD-n` | ordering | [events.md](events.md#ordering) |
| `E-ID-n` | identifiers | [events.md](events.md#identifiers) |
| `E-KEY-n` | the idempotency key | [events.md](events.md#the-idempotency-key) |
| `E-RED-n` | payloads, secrets and redaction | [events.md](events.md#payloads-secrets-and-redaction) |
| `E-ERR-n` | errors | [events.md](events.md#errors) |
| `C-APPLY-n` | applying commands | [commands.md](commands.md) |
| `I-DECIDE-n` | the contract | [interpreter.md](interpreter.md#the-contract) |
| `I-REACT-n` | reactions | [interpreter.md](interpreter.md#reactions) |
| `I-STATE-n` | the state of a run | [interpreter.md](interpreter.md#the-state-of-a-run) |
| `I-RUN-n` | run start | [interpreter.md](interpreter.md#run-start) |
| `I-ENTER-n` | entering a step | [interpreter.md](interpreter.md#entering-a-step) |
| `I-ROUTE-n` | routing | [interpreter.md](interpreter.md#routing) |
| `I-SCOPE-n` | the end of a scope instance | [interpreter.md](interpreter.md#the-end-of-a-scope-instance) |
| `I-ERROR-n` | failure and `onError` | [interpreter.md](interpreter.md#failure-and-onerror) |
| `I-RETRY-n` | retry | [interpreter.md](interpreter.md#retry) |
| `I-TIMEOUT-n` | timeouts | [interpreter.md](interpreter.md#timeouts) |
| `I-SUSPEND-n` | suspension and resumption | [interpreter.md](interpreter.md#suspension-and-resumption) |
| `I-CANCEL-n` | cancellation | [interpreter.md](interpreter.md#cancellation) |
| `I-FINAL-n` | the end of a run | [interpreter.md](interpreter.md#the-end-of-a-run) |
| `I-SKILL-n`, `I-AGENT-n`, `I-BRANCH-n`, `I-MAP-n`, `I-PARALLEL-n`, `I-SUB-n`, `I-WAIT-n`, `I-HUMAN-n`, `I-SET-n`, `I-END-n` | the step kinds | [`steps/`](steps/) |
| `H-TRIG-n` | trigger dispatch | [host/triggers.md](host/triggers.md) |
| `H-LIFE-n` | the lifecycle of a version | [host/lifecycle.md](host/lifecycle.md) |
| `H-GATE-n` | gate results and promotion | [host/lifecycle.md](host/lifecycle.md) |
| `H-REQ-n` | reading requests to the control API | [host/requests.md](host/requests.md) |
| `H-EVAL-n` | running and scoring an evaluation suite | [host/evaluation.md](host/evaluation.md) |
| `H-ROLL-n` | canaries, their assignment, analysis, promotion and abort, and shadow runs | [host/rollouts.md](host/rollouts.md) |
| `H-DRIFT-n` | watching versions for drift, windows, gaps, breaches and the event `drift.breached` | [host/drift.md](host/drift.md) |

An identifier is stable. Once a release contains a rule, its identifier keeps its meaning; a rule that is removed leaves a gap that is never filled, and a new rule takes the next number of its area. A rule that changes so much that a case citing it would be misled gets a new identifier.

A rule of the host is defined by a paragraph that begins with its identifier and a full stop in bold, `**H-TRIG-1. …**`, in a chapter in [`host/`](host/), and nowhere else; every bold identifier of a rule of the host is read as a definition. `pgspec generate` fails when such an identifier is written in another form or outside `host/`, when one is defined twice, and, until a rule of the host is removed, when the numbers of an area do not run from 1 without a gap, so that no rule escapes the [coverage report](../conformance/COVERAGE.md#host-rules).

## What belongs here

- **Events** — the facts that an engine records about a run. A run is event-sourced: its state is derived from its events and from nothing else.
- **Commands** — the requests that the interpreter makes, and the event that each command records.
- **The interpreter's contract** — how an engine turns the manifests and the events so far into the next commands, including ordering, determinism, failure, retry and recovery.
- Rules for verifying manifests that a schema alone cannot express, such as references between manifests.

## What does not belong here

- The shape of manifests. That belongs in [`schemas/`](../schemas/README.md).
- Test cases. Every rule here is exercised by cases in [`conformance/`](../conformance/README.md), but the cases live there.
- How a particular engine stores events, schedules work or exposes an API. The semantics describe behaviour that can be observed, not how an engine is built.
- Explanations, tutorials and rationale. They belong in [`docs/`](../docs/README.md).
