# Environment

An `Environment` manifest describes one place where runs execute, such as `dev`, `staging` or `prod`. It binds what the other manifests name only abstractly: the local names of connections to `Connection` manifests, secret names to a secret store, the channels of processes and agents to versions, and the users and groups that human steps and triggers name to the people who exist there. It also decides which effects skills may have there, and how much of the data of runs is kept. The schema is [`environment.schema.json`](../../schemas/environment.schema.json).

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. It builds on the [shared definitions](common.md) and on [Versions of manifests](../versioning.md). The examples come from the laboratory of the other chapters; complete environments are in [`examples/valid/environment/`](../../examples/valid/environment/).

## Contents

- [The manifest](#the-manifest)
- [Connections](#connections)
- [Secret store](#secret-store)
- [Principals](#principals)
- [Channels](#channels)
- [Effects](#effects)
- [Payload capture](#payload-capture)
- [Static rules](#static-rules)

## The manifest

`Environment` is not a versioned kind: its `metadata` is [`metadata.schema.json`](../../schemas/common/metadata.schema.json), and an environment is identified by its name. Every member of `spec` is optional.

```yaml
apiVersion: processgrid/v1alpha1
kind: Environment
metadata:
  name: prod
spec:
  connections:
    lab-database:
      connection: lims-primary
  secretStore:
    store: lab-vault
    prefix: lab/prod
  principals:
    - group:lab-technicians
    - user:avery.lab
  channels:
    processes:
      sample-intake:
        stable: 1.4.0
        canary: 1.5.0-rc.2
  effects:
    deny:
      - money.move
  payloadCapture:
    inputs: digest
    outputs: full
```

| Member of `spec` | Meaning |
| --- | --- |
| `connections` | The connection bindings: local names to `Connection` manifests. |
| `secretStore` | The store from which secrets are supplied. |
| `principals` | The users and groups that exist in the environment. |
| `channels` | The channel pointers of processes and agents. |
| `effects` | Which effects are allowed and which are denied. |
| `payloadCapture` | What of inputs and outputs the history of a run keeps. |

## Connections

A skill, an agent or a trigger does not name the system it talks to; it names a connection by a **local name**, such as `lab-database`. `connections` maps each local name to the `Connection` manifest that it stands for in this environment, so that the same process uses a test database in `staging` and the production database in `prod` without a change to any manifest but the environment.

```yaml
connections:
  lab-database:
    connection: lims-primary
  balance-gateway:
    connection: balance-gateway-hall-b
```

A local name is a kebab-case [name](common.md#names); `connection` is the name of a `Connection` manifest. A manifest that runs in the environment MUST find every local name it uses bound there.

## Secret store

Manifests name secrets and never hold them ([Secret references](common.md#secret-references)). `secretStore` names the store from which the environment supplies their values: `store` is the name of a store that the engine or its host provides, and how the engine reaches it is outside this specification. `prefix`, when given, is put before the name of every secret, followed by `/`, so that several environments can share one store: with `prefix: lab/prod`, the secret `lab-database/password` is looked up as `lab/prod/lab-database/password`.

An environment without `secretStore` supplies no secret. Whether every secret a manifest names exists in the store is a static rule, below; that the value of a secret is never recorded is stated with [secret references](common.md#secret-references).

## Principals

A **principal** is a user, written `user:<id>`, or a group of users, written `group:<id>`, with an identifier as a [human step](process.md#human) writes its assignees: it begins with a letter or a digit and consists of letters, digits, `.`, `_`, `@`, `+` and `-`. `principals` lists, each once, the principals that exist in the environment:

```yaml
principals:
  - group:lab-technicians
  - group:reviewers
  - user:avery.lab
  - user:robin.lab
```

- When an environment has `principals`, the principals that exist in it are exactly those it lists. Without it, the environment does not list them, and they are those that the host of the engine provides, which is outside this specification.
- The principals that manifests name are resolved against the principals of the environment the run executes in: the assignees of a [human step](process.md#human) and of its escalation, and the `allowed` of a [`manual` trigger](trigger.md#manual). A person acts on a task only through a principal that exists: an engine MUST NOT record a `human-task.claimed`, `human-task.delegated` or `human-task.answered` ([E-HIST-9](../../semantics/events.md#the-history)) whose principal, or whose `to`, does not exist in the environment. An assignee that a step computes with an expression and that does not exist therefore names no one who can answer; an assignee or an entry written literally that does not exist is reported before anything runs ([PGV122](../validation.md#pgv122), [PGV105](../validation.md#pgv105)).
- Which users belong to a group is not part of the environment; it is known to the host that provides the users, and it decides who may answer for a group.

## Channels

`channels` holds the [channel pointers](../versioning.md#channels) of the environment: for each process, under `processes`, and for each agent, under `agents`, a map from the name of a channel to the one version it points to. A pointer is an exact version, never a range.

```yaml
channels:
  processes:
    sample-intake:
      stable: 1.4.0
      canary: 1.5.0-rc.2
  agents:
    sample-classifier:
      stable: 2.1.0
```

Moving a pointer is applying the environment with another version for it; a rollback moves it back. What a pointer may point to, how a run started through it pins its version, and why a run that has started never changes its version, are defined in [Channels](../versioning.md#channels).

### Canary and shadow

A channel MAY point to an object instead of a version: `version`, the version it points to, with a `canary`, a `shadow`, or both.

```yaml
channels:
  processes:
    sample-intake:
      stable:
        version: 1.4.0
        canary:
          version: 1.5.0
          percentage: 5
        shadow: 1.6.0-rc.1
```

| Member | Required | Meaning |
| --- | --- | --- |
| `version` | yes | The version the channel points to. |
| `canary.version` | with `canary` | The version that the runs assigned to the canary start with. |
| `canary.percentage` | with `canary` | The share of the runs started through the channel that are assigned to the canary, in per cent from 0 to 100 in steps of 0.01. |
| `shadow` | no | The version that runs beside every run started through the channel, on the same input, with its effects suppressed. |

A pointer that is a version alone is the same as the object with that `version` and nothing else. The schema of the canary is [`canary.schema.json`](../../schemas/common/canary.schema.json).

- **Canary.** Every run started through the channel is assigned to the canary or not by its identifier alone, the same way on every host: a run whose **bucket**, a number from 0 to 9999 computed from the SHA-256 hash of its identifier, is less than the percentage times 100 starts with the canary version, and every other run with the version of the channel ([H-ROLL-3, H-ROLL-4](../../semantics/host/rollouts.md#assignment)). When the [policy](policy.md#canary-analysis) of the environment has a canary analysis, the host scores the runs assigned to the canary window by window and promotes the canary to the version of the channel, or removes it ([Analysis of a canary](../../semantics/host/rollouts.md#analysis-of-a-canary)).
- **Shadow.** For every run started through the channel, the host also starts a **shadow run** of the shadow version with the same input. A shadow run reads and calls models, but every other effect of it is suppressed, it asks no person anything, its result is returned to no one and it moves no pointer ([Shadow runs](../../semantics/host/rollouts.md#shadow-runs)).
- The canary version and the shadow version are set and moved like the version of the channel, under the same conditions, except that a canary of more than 0 % and less than 100 % and a shadow need no `drift` gate ([H-ROLL-1](../../semantics/host/rollouts.md#the-canary-and-the-shadow-of-a-channel)), and a version that is one of them cannot be retired.
- A channel named `canary`, as in the example above, is an ordinary channel that callers target by name; a `canary` member gives a share of the runs of one channel to another version without the callers choosing it.

## Effects

`effects` decides which [effects](common.md#effects) the skills that run in the environment may have.

- `allow`, when given, lists the effects that are allowed; every other effect is denied. Without `allow`, every effect is allowed that `deny` does not name.
- `deny` lists effects that are denied, whatever `allow` says.

A skill MAY run in the environment only when every effect it declares is allowed and none is denied. An engine MUST NOT start a step that would invoke a skill whose effects are not permitted, and the static rules below find such a skill before anything runs. An effect is named exactly, by its full name: there are no wildcards, and allowing `network.write` does not allow `lab-instruments/centrifuge.start`.

```yaml
effects:
  allow:
    - network.read
    - database.read
    - model.invoke
  deny:
    - money.move
```

## Payload capture

The history of a run records the inputs and outputs of the run, of its steps and of the calls its steps make. `payloadCapture` decides how much of each such payload the history keeps once the run has ended:

| Mode | What is kept |
| --- | --- |
| `full` | The value itself. |
| `digest` | The [digest of the JSON value](../versioning.md#the-hash) and the length in bytes of its canonical JSON, so that two runs can be compared without their data being kept. |
| `none` | Only that there was a value. |

`inputs` applies to the input of a run, of each step and of each call that a step makes, such as a model call or a tool call of an agent; `outputs` applies to every output and to the payload of every typed failure. Both are `full` by default. Which payload of which event each one applies to is listed in [E-RED-2](../../semantics/events.md#payloads-secrets-and-redaction).

- While a run has not ended, an engine keeps what it needs to continue it, whatever the mode. When the run ends, each payload is reduced to what its mode keeps, as [E-RED-2](../../semantics/events.md#payloads-secrets-and-redaction) requires: the value stays in its place in the event as `null`, and the event's `redacted` records, under the JSON pointer of the value, the mode and, for `digest`, the digest and the length ([E-RED-3](../../semantics/events.md#payloads-secrets-and-redaction)). A history so reduced is valid against the same event schema as the history of a run in progress ([E-RED-5](../../semantics/events.md#payloads-secrets-and-redaction)).
- Secrets are never kept in any mode ([Secret references](common.md#secret-references)).
- A gate that compares the payloads of past runs, such as the [drift gate](policy.md#the-gates), needs `full` for what it compares.

## Static rules

The static rules of an environment — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern an environment are:

- [PGV015](../validation.md#pgv015) — Reference or name resolves to no manifest.
- [PGV047](../validation.md#pgv047) — Connection is not bound in the environment.
- [PGV041](../validation.md#pgv041) — Secret does not exist in the secret store.
- [PGV063](../validation.md#pgv063) — Channel points to a version it may not point to.
- [PGV064](../validation.md#pgv064) — Channel points to a deprecated version (warning).
- [PGV050](../validation.md#pgv050) — Effect is not declared.
- [PGV053](../validation.md#pgv053) — Effect is both allowed and denied.
- [PGV054](../validation.md#pgv054) — Effect is not permitted by the environment.
- [PGV106](../validation.md#pgv106) — Drift gate without payloads kept in full.
- [PGV105](../validation.md#pgv105) — User or group does not exist in the environment.
- [PGV122](../validation.md#pgv122) — Assignee does not exist in the environment.
