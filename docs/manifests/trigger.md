# Trigger

A `Trigger` manifest binds a source of events to a process: each time the source fires, the trigger starts a run of the process with an input it computes from the event. The schema is [`trigger.schema.json`](../../schemas/trigger.schema.json); the `spec` of each of the eight built-in types has its own schema in [`schemas/triggers/`](../../schemas/triggers/). How a package adds a trigger type is described in [Trigger types of packages](#trigger-types-of-packages), with the schema [`trigger-type-declarations.schema.json`](../../schemas/common/trigger-type-declarations.schema.json).

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. It builds on the [shared definitions](common.md) and on the chapter [Process](process.md). The examples come from the laboratory of those chapters; a complete trigger of every type is in [`examples/valid/trigger/`](../../examples/valid/trigger/).

## Contents

- [The manifest](#the-manifest)
- [Target](#target)
- [Input and the scope `trigger`](#input-and-the-scope-trigger)
- [The built-in types](#the-built-in-types)
- [Trigger types of packages](#trigger-types-of-packages)
- [Static rules](#static-rules)

## The manifest

`Trigger` is not a versioned kind: its `metadata` is [`metadata.schema.json`](../../schemas/common/metadata.schema.json), and a trigger is identified by its name. `spec` is discriminated by `type`, one of `api`, `webhook`, `schedule`, `event`, `condition`, `state`, `channel` and `manual`; each type has its own members and no others.

```yaml
apiVersion: processgrid/v1alpha1
kind: Trigger
metadata:
  name: nightly-calibration
spec:
  type: schedule
  target:
    process: balance-calibration
    channel: stable
  schedule:
    type: cron
    cron: 30 2 * * 1-5
  timeZone: Europe/Lisbon
  catchUp: one
```

Every type has `type` and `target`. Every type except `api` and `manual` MAY have `input`; `webhook`, `event`, `state` and `channel` MAY have a `filter`, a boolean whole-value [expression](common.md#expressions-templates-and-plain-paths) over the scope `trigger`: an event for which it is false starts no run.

## Target

`target` names the process a run is started of, by its [name](common.md#names), and the **channel** that selects its version, such as `stable` or `canary`. A trigger never names a version or a version range: the version is the one the channel points to in the environment when the run starts, and the run keeps that version to its end. Moving a channel changes the version that later runs start with, and no trigger has to change.

```yaml
target:
  process: sample-intake
  channel: stable
```

## Input and the scope `trigger`

Each type defines a **context**: the value of the scope [`trigger`](../../profiles/expression-cel.md#scopes) in the expressions of the trigger, which describes the event that fired. `trigger` is the only scope visible in a trigger.

`input` is the input of the run: a value whose strings may hold expressions over `trigger` ([H-TRIG-4](../../semantics/host/triggers.md#firing-and-the-run-it-starts)). When a trigger fires and what run it starts are defined in [Trigger dispatch](../../semantics/host/triggers.md). Without `input`, the input of the run is the `payload` of the context, for a type whose context has one, and the empty object otherwise. For `api` and `manual` the caller gives the input of the process directly, and they have no `input`.

| Type | Context |
| --- | --- |
| `api`, `manual` | none visible to expressions; the input is the body of the call or the answer of the form |
| `webhook` | `payload`, the body of the request; `headers`, a map from lower-case header name to value, of which the header fields a `filter` or an `input` reads are part of what makes a retried request the same request ([H-TRIG-38](../../semantics/host/triggers.md#retries-of-an-endpoint)); `receivedAt`, a timestamp |
| `schedule` | `scheduledFor`, the time the firing was scheduled for; `firedAt`, the time it fired, a later time after jitter or catch-up |
| `event` | `payload`, the payload of the message; `topic`; `id`, the identifier of the message; `publishedAt`, a timestamp |
| `condition` | `value`, the polled value, of the output type of the source; `observedAt`, the time of the poll |
| `state` | `event`, the lifecycle event that fired; `run`, with the `id`, the `process`, the `version` and, for `run-failed`, the `error` of the watched run, a typed failure with `type`, `message` and `payload`; `step`, with the `id` and the `output` or `error` of the step, for the events of steps and tasks; `state`, the state of the watched run after the event; for `drift-breached`, `event` and `drift` alone, the event [`drift.breached`](../../semantics/host/drift.md#the-event) as the host recorded it, of the schema [`host-event.schema.json`](../../schemas/semantics/host-event.schema.json) |
| `channel` | the context schema that the package declares for the trigger type |

A context is a closed record with exactly the members of the table. Times are timestamps of the expression profile, identifiers and names are strings, the `payload` of `webhook` and `event` has the payload type the trigger declares, or is any JSON value when it declares none, and the `output` and `state` of a watched run have the types the watched process declares.

## The built-in types

### `api`

A run starts when a caller calls the endpoint that the environment exposes for the trigger; the body of the call is the input of the run. Schema: [`triggers/api.schema.json`](../../schemas/triggers/api.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `mode` | yes | `sync`, `async` or `streaming`. |
| `timeout` | no | In `sync`, how long the call stays open before it is answered as in `async`; in `streaming`, how long the call waits for the stream to begin before it is answered so. A stream that has begun goes on to the end of the run. |

- `sync`: the call waits for the run and is answered with its output or with its typed failure.
- `async`: the call is answered at once with the identifier of the run. The caller polls for the result with that identifier, or gives a callback URL with the call, an absolute `https` URL, to which the result is posted when the run ends ([H-TRIG-10](../../semantics/host/triggers.md#api)).
- `streaming`: the call is answered with a stream of server-sent events that report the progress of the run and end with its result.

What a host answers in each mode, the callback, the timeout, and a body that does not have the input type of the process are defined in [H-TRIG-7](../../semantics/host/triggers.md#api) to [H-TRIG-12](../../semantics/host/triggers.md#api).

### `webhook`

A run starts when another system posts a request to a URL that the environment generates for the trigger. Schema: [`triggers/webhook.schema.json`](../../schemas/triggers/webhook.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `signature` | yes | How a request is verified, discriminated by `scheme`. |
| `payload` | no | The type of the body; a request whose body does not have it is rejected. |
| `input`, `filter` | no | See above. |

The `filter` reads `trigger.payload` with the declared `payload` type, so it is evaluated only for a request that has been verified and whose body has that type; a request for which it is false starts no run, as an event of the other types does. Schema: the member `filter` of [`triggers/webhook.schema.json`](../../schemas/triggers/webhook.schema.json), as for `event`, `state` and `channel`.

With `scheme: hmac` the request carries an HMAC of its exact body, computed with `algorithm` (`sha256` or `sha512`) and the shared `secret`, a [secret reference](common.md#secret-references), in the header `header`, written in `encoding` (`hex`, the default, or `base64`) after an optional `prefix`. `scheme: none` accepts requests without verification; it exists so that an unsigned webhook is a stated choice and never an omission. How a host verifies a request, in which order it checks the signature, the payload and the filter, and what it answers are defined in [H-TRIG-13](../../semantics/host/triggers.md#webhook) to [H-TRIG-18](../../semantics/host/triggers.md#webhook).

### `schedule`

A run starts at the times of a schedule. Schema: [`triggers/schedule.schema.json`](../../schemas/triggers/schedule.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `schedule` | yes | When to fire, discriminated by `type`: exactly one of `cron`, `interval` and `once`. |
| `timeZone` | no | The IANA time zone in which a cron expression is read; by default `UTC`. |
| `jitter` | no | The longest random delay added to each firing. |
| `catchUp` | no | `skip` (the default), `one` or `all`. |
| `overlap` | no | `skip` (the default), `allow`, `queue` or `replace`. |
| `input` | no | See above. |

The forms of `schedule`:

- `{type: cron, cron: <expression>}` fires at the times the cron expression matches in `timeZone`. A cron expression has five fields separated by single spaces — minute (0–59), hour (0–23), day of the month (1–31), month (1–12) and day of the week (0–6, Sunday being 0) — and each field is `*`, a number, a range `a-b`, a list of these separated by `,`, or `*` or a range followed by a step `/n`. When both the day of the month and the day of the week are restricted, a day matches when either matches. How local times become instants across a change to or from daylight saving time is defined in [H-TRIG-19](../../semantics/host/triggers.md#schedule) to [H-TRIG-22](../../semantics/host/triggers.md#schedule), with a table of worked instants.
- `{type: interval, interval: <duration>}` fires every interval, the first time one interval after the trigger is enabled.
- `{type: once, at: <timestamp>}` fires once at that RFC 3339 date and time with an offset.

The schema rejects a schedule with more than one form, such as a `cron` beside an `interval`.

`jitter` delays each firing by a random duration from zero up to `jitter` ([H-TRIG-25](../../semantics/host/triggers.md#schedule)). `catchUp` decides what happens to the firings that were missed while the trigger could not fire, for example while the engine was stopped: `skip` drops them, `one` starts one run for all of them, with the context of the latest, and `all` starts one run for each, in order. `overlap` decides what happens when the trigger fires while a run it started earlier has not ended: `skip` drops the firing, `allow` starts the run anyway, `queue` starts it when the earlier run ends, keeping at most one waiting firing, and `replace` cancels the earlier run and starts the new one. The rules are [H-TRIG-23](../../semantics/host/triggers.md#schedule) to [H-TRIG-27](../../semantics/host/triggers.md#schedule).

### `event`

A run starts when a message that passes the filter arrives on a topic of the environment's event bus. Schema: [`triggers/event.schema.json`](../../schemas/triggers/event.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `topic` | yes | The name of the topic: kebab-case names separated by `.`, such as `lab.samples.received`. |
| `payload` | no | The type of the payload; a message whose payload does not have it starts no run. |
| `filter`, `input` | no | See above. |

A message starts at most one run of a trigger, even when it is delivered more than once: the identifier of the message is the key ([H-TRIG-28](../../semantics/host/triggers.md#event), [H-TRIG-29](../../semantics/host/triggers.md#event)).

### `condition`

A source is polled at an interval, and a run starts when a condition over the polled value changes from false to true: the trigger is edge-triggered, not level-triggered. Schema: [`triggers/condition.schema.json`](../../schemas/triggers/condition.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `source` | yes | What is polled: a skill, `uses` as `name@range`, invoked at each poll with the literal input `with`; its output is the polled value. |
| `interval` | yes | The time between two polls. |
| `condition` | yes | A boolean whole-value expression over `trigger`, in which `trigger.value` is the polled value. |
| `debounce` | no | How long the condition must stay true over consecutive polls before the trigger fires. |
| `rearm` | no | `when-false` (the default) or `never`. |
| `cooldown` | no | The shortest time between two firings. |
| `input` | no | See above. |

The trigger is **armed** when it is enabled. An armed trigger fires when the condition has been true at every poll for at least `debounce`, and is then **disarmed**. With `rearm: when-false` it is armed again at the first poll at which the condition is false, so that it fires once for each change from false to true; with `rearm: never` it fires once only. `cooldown` keeps a re-armed trigger from firing again before that time has passed since it last fired. A poll whose skill fails changes nothing: the condition is neither true nor false at it. The rules are [H-TRIG-30](../../semantics/host/triggers.md#condition) to [H-TRIG-34](../../semantics/host/triggers.md#condition).

### `state`

A run starts when a lifecycle event of a run, a step or a task of another process occurs, or when the host records that a version of that process drifted, and the event passes the filter. Schema: [`triggers/state.schema.json`](../../schemas/triggers/state.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `process` | yes | The name of the process whose runs are watched, in every version. |
| `events` | yes | The lifecycle events that fire the trigger. |
| `steps` | no | The identifiers of the steps whose step and task events fire the trigger; without it, those of every step. |
| `filter`, `input` | no | See above. |

| Event | Occurs when |
| --- | --- |
| `run-started`, `run-completed`, `run-failed`, `run-cancelled` | a run of the process starts, completes, fails or is cancelled |
| `state-changed` | the state of a run changes; with a filter, this selects a state field reaching a value |
| `step-completed`, `step-failed` | a step completes or fails after its last attempt |
| `task-created`, `task-overdue`, `task-answered` | the task of a `human` step is created, passes its due time or is answered |
| `drift-breached` | the host records the event `drift.breached` for a version of the process in the environment: its live runs fell further below its release baseline than the drift gate of the policy allows ([Drift](../../semantics/host/drift.md)) |

Which event of the history of a run each lifecycle event corresponds to is defined in [Lifecycle events of state triggers](../../semantics/events.md#lifecycle-events-of-state-triggers), and when the trigger fires in [H-TRIG-35](../../semantics/host/triggers.md#state): the runs watched are those of the process, never a [shadow run](../../semantics/host/rollouts.md#shadow-runs) or a child it starts, so a run with a shadow starts, completes or fails once for the trigger; `drift-breached` is no event of a history, and fires the trigger as [H-TRIG-40](../../semantics/host/triggers.md#state) says. `steps` does not apply to it.

### `channel`

A run starts when a message arrives in a messaging system, such as a chat or a mail box. The core defines no channel of its own: `channel` names a trigger type that a package declares, as `<package>/<name>`, and `config` is its configuration, of the configuration schema the package declares; the context is of the context schema the package declares. Schema: [`triggers/channel.schema.json`](../../schemas/triggers/channel.schema.json).

```yaml
type: channel
target:
  process: sample-intake
  channel: stable
channel: lab-chat/mention
config:
  room: bench-requests
input:
  sampleId: ${ trigger.payload.text }
  submittedBy: ${ trigger.payload.author }
```

`target.channel` and the member `channel` are unrelated: the first selects the version of the process, the second the trigger type.

### `manual`

A run starts when a person starts it. The engine generates a form from the input type of the process, and the answer is the input of the run. `allowed` lists the users and groups who may start it, in the form `user:<id>` or `group:<id>` of the assignees of a [`human` step](process.md#human); without it, whoever the environment permits to start runs of the process may ([H-TRIG-36](../../semantics/host/triggers.md#manual)). Schema: [`triggers/manual.schema.json`](../../schemas/triggers/manual.schema.json).

## Trigger types of packages

A package adds a trigger type by declaring it in its `Package` manifest, as a map in the form of [`trigger-type-declarations.schema.json`](../../schemas/common/trigger-type-declarations.schema.json); where in the manifest the map lies is defined by the schema of that kind.

```yaml
lab-chat/mention:
  description: A message in a room of the laboratory chat that mentions the bot.
  config:
    type: object
    properties:
      room:
        type: string
    required:
      - room
    additionalProperties: false
  context:
    type: object
    properties:
      payload:
        type: object
        properties:
          text:
            type: string
          author:
            type: string
        required:
          - text
          - author
        additionalProperties: false
    required:
      - payload
    additionalProperties: false
```

- The name of a declared trigger type MUST have the form `<package>/<name>`, where `<package>` is the name of the declaring package and `<name>` a kebab-case name. A package MUST NOT declare a type in the namespace of another package, and no declared type can replace a built-in type, because a built-in type has no namespace.
- A declaration has a `description`, a `config` schema, the type of the `config` of a trigger of this type, and a `context` schema, the type of the scope `trigger`. The context is a record; its member `payload`, when it has one, is the input of a run of a trigger without `input`.
- A trigger uses a declared type through the built-in type `channel`. A package that declares a type also provides its implementation to the engines that support it; how is outside this specification.

## Static rules

The static rules of a trigger and of a declaration of a trigger type — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern a trigger are:

- [PGV015](../validation.md#pgv015) — Reference or name resolves to no manifest.
- [PGV096](../validation.md#pgv096) — Channel does not exist in the environment.
- [PGV021](../validation.md#pgv021) — Value is not assignable to the type that receives it.
- [PGV023](../validation.md#pgv023) — Expression does not have the type its position requires.
- [PGV097](../validation.md#pgv097) — Time zone is not in the IANA database.
- [PGV098](../validation.md#pgv098) — Cron expression has a field out of range.
- [PGV085](../validation.md#pgv085) — Duration must be greater than zero.
- [PGV099](../validation.md#pgv099) — One-off schedule lies in the past (warning).
- [PGV056](../validation.md#pgv056) — Skill that may not change anything declares a changing effect.
- [PGV100](../validation.md#pgv100) — State trigger names a step its process does not have.
- [PGV101](../validation.md#pgv101) — State trigger starts runs without end (warning).
- [PGV102](../validation.md#pgv102) — Trigger type is not declared.
- [PGV103](../validation.md#pgv103) — Configuration is not valid for its trigger type.
- [PGV071](../validation.md#pgv071) — Declared name is outside the namespace of its package.
- [PGV104](../validation.md#pgv104) — Context of a trigger type is not a record.
- [PGV105](../validation.md#pgv105) — User or group does not exist in the environment.
