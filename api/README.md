# The control API

The contract that a host of an engine exposes over HTTP, so that a user interface or another service can drive any engine in the same way: apply packages and manifests, validate them, move versions through their lifecycle, point channels, start and follow runs, act on the tasks of human steps, and call the endpoints of `api` and `webhook` triggers. A **host** is the program that runs an engine as a service; this contract binds a host, and an engine that is used as a library without one has nothing to expose.

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The contract was proposed in [RFC 0009](../rfcs/0009-control-api.md).

## Contents

- [Files](#files)
- [The operations](#the-operations)
- [Bodies and schemas](#bodies-and-schemas)
- [Errors](#errors)
- [The request document](#the-request-document)
- [Authentication](#authentication)
- [Idempotency](#idempotency)
- [Pagination](#pagination)
- [The order of lists](#the-order-of-lists)
- [What the history gives](#what-the-history-gives)
- [Trigger endpoints](#trigger-endpoints)
- [The catalogue](#the-catalogue)
- [Conformance and checks](#conformance-and-checks)

## Files

| Path | Contents |
| --- | --- |
| [`control-api.openapi.yaml`](control-api.openapi.yaml) | The contract: an OpenAPI 3.1.1 document with every operation, parameter, response and body. |
| `README.md` | This chapter: the rules every operation follows, and the codes of the area `A`. |

A host MUST offer every operation of the contract, at the paths it gives relative to a base URL of the host's choice, with the parameters, bodies and responses it gives. A host MAY offer more operations; they are not part of the contract and no client can rely on them.

## The operations

| Operation | Method and path | What it does |
| --- | --- | --- |
| `applyManifests` | `POST /manifests` | Applies manifests after the static gate passes on all of them: a versioned kind enters the registry as `draft`. |
| `applyPackage` | `POST /packages` | Applies a package as a whole, its descriptor as a version of the kind `Package`. |
| `validateManifests` | `POST /validate` | Validates manifests statically and changes nothing. |
| `listVersions` | `GET /versions` | Lists the versions of the registry. |
| `getVersion` | `GET /versions/{kind}/{name}/{version}` | Gives one version with its manifest. |
| `transitionVersion` | `POST /versions/{kind}/{name}/{version}/transitions` | Moves a version to another state of its [lifecycle](../docs/versioning.md#lifecycle). |
| `listChannels` | `GET /environments/{environment}/channels` | Lists the channel pointers of an environment. |
| `getChannel` | `GET /environments/{environment}/channels/{kind}/{name}/{channel}` | Gives one channel pointer. |
| `moveChannel` | `PUT /environments/{environment}/channels/{kind}/{name}/{channel}` | Points a channel to a version. |
| `rollBackChannel` | `POST /environments/{environment}/channels/{kind}/{name}/{channel}/rollback` | Moves a channel back to the version before its latest move. |
| `startRun` | `POST /environments/{environment}/processes/{process}/channels/{channel}/runs` | Starts a run through a channel. |
| `listRuns` | `GET /runs` | Lists runs. |
| `getRun` | `GET /runs/{runId}` | Gives one run with its input and result. |
| `cancelRun` | `POST /runs/{runId}/cancel` | Records `run.cancel-requested`. |
| `signalRun` | `POST /runs/{runId}/signals` | Records `signal.received`. |
| `getRunHistory` | `GET /runs/{runId}/history` | Reads the history of a run. |
| `listTasks` | `GET /tasks` | Lists the tasks of human steps. |
| `getTask` | `GET /runs/{runId}/tasks/{activation}` | Gives one task. |
| `claimTask` | `POST /runs/{runId}/tasks/{activation}/claim` | Records `human-task.claimed`. |
| `delegateTask` | `POST /runs/{runId}/tasks/{activation}/delegate` | Records `human-task.delegated`. |
| `answerTask` | `POST /runs/{runId}/tasks/{activation}/answer` | Records `human-task.answered`. |
| `callApiTrigger` | `POST /environments/{environment}/triggers/{trigger}/calls` | The endpoint of an `api` trigger. |
| `deliverWebhook` | `POST /environments/{environment}/webhooks/{trigger}` | The endpoint of a `webhook` trigger. |

An operation that records an event in the history of a run MUST record it as the [external event](../semantics/events.md#the-history) of that name, subject to the rules of the history: [E-HIST-7](../semantics/events.md#the-history) on what may be recorded, [E-HIST-8](../semantics/events.md#the-history) on what is checked first and [E-HIST-9](../semantics/events.md#the-history) on who may act on a task. When a rule of the history forbids the event, the host MUST NOT record it and MUST answer with the error the [catalogue](#the-catalogue) gives for it.

The contract carries the operations and the states of the [lifecycle of a version](../docs/versioning.md#lifecycle). What a host does when a version is applied — the static gate runs on every manifest of the request, and an error rejects the whole request with `422` ([H-LIFE-1](../semantics/host/lifecycle.md#applying-a-version)) — when a transition is requested and when a channel moves or is rolled back — the conditions it checks, the error it answers with, and what it records — is defined once in [Version lifecycle and promotion](../semantics/host/lifecycle.md): a version applied again with another digest is answered with `409` and [`PGV059`](../docs/validation.md#pgv059), which names the manifest in `source` and points at its `/metadata/version`; a transition the lifecycle does not allow or whose condition does not hold, with `409` and [`PGV061`](../docs/validation.md#pgv061) at `/body/to`; a breaking release, with `409` and [`PGV062`](../docs/validation.md#pgv062) at `/path/version`; a channel pointer that is not allowed, with `409` and [`PGV063`](../docs/validation.md#pgv063) at `/body/version` of a move, or at `/path/channel` of a rollback.

`startRun` resolves the channel once and pins the version it points to, as [Channels](../docs/versioning.md#channels) requires. The `run.started` of such a run has the `trigger` `{type: control-api}`, without a `name`.

## Bodies and schemas

Every body is JSON, with the media type `application/json`, except the stream of a `streaming` trigger. Every schema of the contract is JSON Schema 2020-12 (`jsonSchemaDialect`), and refers to the schemas of the specification wherever one exists: a manifest is an [envelope](../schemas/common/envelope.schema.json), a diagnostic is a [diagnostic](../schemas/common/diagnostic.schema.json), an event of a history is an [event](../schemas/semantics/event.schema.json), and identifiers, principals, timestamps, digests and pins are the [shared values of runs](../schemas/common/run.schema.json). Every object is closed unless its description says why it is open.

A host MUST answer with bodies valid against the schemas of the contract, and MUST reject a request whose body or parameters are not valid against them with the status the contract gives — `400` for a parameter of the query, `422` for the body — and with the diagnostics of the [schema violation](../docs/diagnostics.md#diagnostics-of-a-schema-violation), each at its place in the [request document](#the-request-document). The text of a parameter of the query is read as the type of its schema where it spells a value of that type ([H-REQ-1](../semantics/host/requests.md#parameters-of-the-query)). A manifest of a request whose envelope is valid but which is not valid under the schema of its kind is reported in the same way, with its name in `source` and the pointer into the manifest.

## Errors

Every response with a status of `400` or more MUST have the body `Errors` of the contract: an object whose `diagnostics` hold at least one [diagnostic](../docs/conventions.md#diagnostics) of severity `error`, in the diagnostic format of the specification. A client reads what went wrong from `code`, `pointer` and `source`; as everywhere in the specification, the wording of `message` is not stable and is never compared.

| Status | Meaning |
| --- | --- |
| `400` | The body is not JSON data (`PGA002`), or a parameter of the query is not valid. |
| `401` | The request is not authenticated (`PGA011`), or the signature of a webhook does not verify (`PGA010`). |
| `403` | The principal may not do what it asks (`PGA012`), or may not act on the task (`PGA006`). |
| `404` | Something the path names does not exist (`PGA001`). |
| `409` | The request contradicts the state of the host: a run that has ended, a task that is not open or has a claimant, a channel without an earlier version, a transition or a pointer that is not allowed, a breaking release, a version applied again with another digest. |
| `422` | The body violates the contract or a schema it is checked against, a manifest of an apply fails the static gate, a principal does not exist, or an idempotency key is reused for another request. |

When a request has several mistakes, a host MAY report each of them; a client MUST NOT rely on the order of the diagnostics.

## The request document

A diagnostic about a manifest of the request names the manifest in `source` and points into it. Every other diagnostic of an error has no `source`, and its `pointer` addresses the **request document**: the JSON object that a request stands for.

```json
{
  "path": {"runId": "run-5b2e9c"},
  "query": {"limit": "500000"},
  "headers": {"idempotency-key": "retry-7"},
  "body": {"name": "courier-arrived"}
}
```

`path` holds the parameters of the path by name, decoded; `query` the parameters of the query by name; `headers` the header fields by name in lower case; `body` the body as JSON data. A member that the request does not have is absent. A diagnostic MUST point at the most specific value it is about: `/path/runId` for a run that does not exist, `/body/input/sampleId` for a member of the input of a run that does not have its type, `/headers/idempotency-key` for a reused key.

## Authentication

Authentication is a hook of the host. The contract declares it — the security scheme `hostAuthentication`, which applies to every operation except `deliverWebhook` — and does not define it: a host replaces the scheme with its own, such as OAuth 2.0 or mutual TLS.

- A host MUST authenticate every request to an operation that the scheme applies to as one [principal](../docs/manifests/environment.md#principals), `user:<id>`. A request it cannot authenticate MUST be answered with `401` and `PGA011`.
- The principal of a request is the principal that `claimTask`, `delegateTask` and `answerTask` record as `by`, and that `cancelRun` and `signalRun` record as `by`.
- Which principal may call which operation is decided by the host. A request that its principal may not make MUST be answered with `403` and `PGA012`. What a principal may do with a task is not the host's decision: it is [E-HIST-9](../semantics/events.md#the-history), answered with `PGA006`.
- `deliverWebhook` is verified by the `signature` of its trigger instead ([webhook](../docs/manifests/trigger.md#webhook)).

## Idempotency

Every operation that changes state takes the header `Idempotency-Key`, a key of at most 255 printable ASCII characters that the client chooses. A client SHOULD send one with every such request it may retry.

- A host MUST remember the key of a request it carried out, together with its **identity**: the operation, the path, the body, the principal, and the header fields that change what the operation does — for the endpoints of triggers, those [H-TRIG-38](../semantics/host/triggers.md#retries-of-an-endpoint) names: the `Callback-Url` of a call, and the header fields that the `filter` or the `input` of a webhook trigger reads — for at least 24 hours.
- A host MUST compare a request with the identity it remembers for its key only after it has authenticated the request, or verified the signature of a webhook delivery; a request that fails either is answered as such, never with a remembered answer.
- When a request arrives with a key it remembers for the same identity, the host MUST NOT carry the request out again and MUST answer with the status and the body of its first answer.
- When a request arrives with a key it remembers for another identity, the host MUST reject it with `422` and `PGA009` at `/headers/idempotency-key`, and MUST NOT carry it out.
- A request without the header is carried out each time it arrives.

The key of a request is not the [idempotency key of an invocation](../semantics/events.md#the-idempotency-key); the two are unrelated.

## Pagination

Every operation that lists — `listVersions`, `listChannels`, `listRuns`, `getRunHistory` and `listTasks` — answers with one page: an object with `items` and, when items remain after the page, `nextCursor`. It takes the parameters `limit`, the largest number of items of the page, from 1 to 1000 and 50 when it is left out, and `cursor`.

- A page MUST hold `limit` items, or every remaining item when fewer remain. `nextCursor` MUST be present exactly when items remain after the page.
- `cursor` is the `nextCursor` of the previous page, given back as it is; a request without it reads the first page. A cursor is opaque: a client MUST NOT build, read or change one. A cursor that the host did not give, or no longer accepts, MUST be answered with `400` and a diagnostic at `/query/cursor`.
- The filters of a request (`state`, `kind` and the others) apply before the items are divided into pages, and a request with a cursor MUST give the same filters as the request that gave the cursor.

## The order of lists

Every list is in a fixed order, so that two hosts answer the same request about the same state with the same list:

| List | Order |
| --- | --- |
| Versions | By `kind`, then `name`, in ascending order of code points, then by `version` in ascending order of [precedence](../docs/versioning.md#identity). |
| Channels | By `kind`, then `name`, then `channel`, in ascending order of code points. |
| Runs | By `runId`, in ascending order of code points. |
| Events of a history | By `sequence`. |
| Tasks | By `runId`, then `activation`, in ascending order of code points. |
| `applied` of an apply | By `source`, in ascending order of code points. |

## What the history gives

A run and a task are read from the history of the run, and are the same on every host for the same history.

- **Run.** `startedAt` is the `time` of `run.started`, `process`, `environment`, `input` and `trigger` (without its context) are those of `run.started`. `state` is `completed`, `failed` or `cancelled` after the final event of that name, whose `time` is `endedAt`, and `running` before it. `output` is that of `run.completed`, `error` that of `run.failed`.
- **Receipt.** `cancelRun` and `signalRun` answer with the `runId` and the `sequence` of the event they recorded.
- **Task.** A task is identified by its run and the `activation` of its `human-task.created`, whose `time` is `createdAt` and whose `title`, `instructions` and `assignees` it has, the assignees of the latest `human-task.escalated` taking their place. `form` is the form type of the human step in the pinned process. `claimant` is the claimant of [E-HIST-9](../semantics/events.md#the-history). `state` is `answered` after `human-task.answered`, whose `answer` and `by` are `answer` and `answeredBy`, `timed-out` after `human-task.timed-out`, `cancelled` after `human-task.cancelled`, and `open` before any of them.
- **Channel.** A channel is a pointer of an `Environment` manifest the host holds, with its `canary` and its `shadow` when it has them. `moveChannel` and `rollBackChannel` move it as applying the environment with another version for it would, under [H-GATE-3](../semantics/host/lifecycle.md#promotion) to [H-GATE-5](../semantics/host/lifecycle.md#promotion); `moveChannel` gives the channel the canary and the shadow of its request and removes those it leaves out, and a rollback removes both ([H-ROLL-1](../semantics/host/rollouts.md#the-canary-and-the-shadow-of-a-channel)).

## Trigger endpoints

`callApiTrigger` is the endpoint of a trigger of the type [`api`](../docs/manifests/trigger.md#api), and `deliverWebhook` that of a trigger of the type [`webhook`](../docs/manifests/trigger.md#webhook). What a host answers on them, and when it starts a run, is defined once in [Trigger dispatch](../semantics/host/triggers.md):

- a trigger that the environment does not hold, or of another type: [H-TRIG-6](../semantics/host/triggers.md#api);
- the input of a call and the modes `sync`, `async` and `streaming`, the callback and the timeout: [H-TRIG-7](../semantics/host/triggers.md#api) to [H-TRIG-12](../semantics/host/triggers.md#api);
- the signature of a webhook, the order of the checks, the payload and the receipt: [H-TRIG-13](../semantics/host/triggers.md#webhook) to [H-TRIG-18](../semantics/host/triggers.md#webhook);
- what makes a call or a delivery a retry: [H-TRIG-38](../semantics/host/triggers.md#retries-of-an-endpoint).

## The catalogue

The codes of the area `A` report a request to the control API that a host cannot carry out. Each is reported with the severity `error`.

| Code | Severity | Status | Title | Pointer |
| --- | --- | --- | --- | --- |
| <a id="pga001"></a>`PGA001` | error | 404 | Resource does not exist | The parameter of the path, or the member of the body, that names it: `/path/runId`, `/path/trigger`, `/body/environment`. |
| <a id="pga002"></a>`PGA002` | error | 400 | Request body is not JSON data | `/body`. |
| <a id="pga003"></a>`PGA003` | error | 409 | Run has ended | `/path/runId`. |
| <a id="pga004"></a>`PGA004` | error | 409 | Task is not open | `/path/activation`. |
| <a id="pga005"></a>`PGA005` | error | 409 | Task already has a claimant | `/path/activation`. |
| <a id="pga006"></a>`PGA006` | error | 403 | Principal may not act on the task | `/path/activation`. |
| <a id="pga007"></a>`PGA007` | error | 422 | Principal does not exist in the environment | The member of the body that names it: `/body/to`. |
| <a id="pga008"></a>`PGA008` | error | 409 | Channel has no earlier version | `/path/channel`. |
| <a id="pga009"></a>`PGA009` | error | 422 | Idempotency key is reused for another request | `/headers/idempotency-key`. |
| <a id="pga010"></a>`PGA010` | error | 401 | Webhook signature does not verify | The header of the signature that the trigger names, in lower case, or `/headers` when the request does not have it. |
| <a id="pga011"></a>`PGA011` | error | 401 | Request is not authenticated | `/headers`. |
| <a id="pga012"></a>`PGA012` | error | 403 | Request is not authorised | `""`, the whole request. |

The [registry of diagnostic codes](../schemas/common/diagnostic-codes.json) gives the status of each code, and its pointer where the table fixes one, in machine-readable form; a test of the checker keeps the two in step, and the checker requires every diagnostic that an http case expects with a code of this area, whatever matcher it is in, to have that status and that pointer, the severity `error` and no `source` ([the case format](../conformance/README.md#http)).

An action on a task of a run that has ended — `claimTask`, `delegateTask` or `answerTask` — is answered with `PGA003` alone, not with `PGA004` beside it, although the task is not open either ([H-REQ-2](../semantics/host/requests.md#tasks-of-a-run-that-has-ended)).

The other errors of the control API are reported with the codes of the rules they break: the areas `S` for a schema violation and `V` for `PGV059`, `PGV061`, `PGV062` and `PGV063`.

## Conformance and checks

The conformance suite tests the contract with cases of the type [`http`](../conformance/README.md#http), in [`conformance/cases/http/`](../conformance/cases/http): each gives the state of a host and a sequence of requests, and expects the response to each. Every operation has at least one case that succeeds, with a `2xx` response to it, and one that fails, with a `4xx` or `5xx` response to it, which `pgspec generate` checks; a request marked as outside the contract never counts as one that succeeds; [`COVERAGE.md`](../conformance/COVERAGE.md#operations-of-the-control-api) lists the cases of each operation.

`uv run --project tools pgspec api` checks the contract and the cases ([tools/README.md](../tools/README.md#the-control-api)): the contract is OpenAPI 3.1.1, every `$ref` of it resolves inside the specification, and every operation has an `operationId`, a success response and an error response with the error body; every request of a case is an operation of the contract and validates against it — its parameters of the path and the query, its header fields against the header parameters the operation declares, except the header fields that the addressed webhook trigger reads — its signature header, and those its `filter` or its `input` reads — and its body — except at the one part a request marked as outside the contract names, and every expected response agrees with the response the operation declares, as [the case format](../conformance/README.md#http) requires, with each code of the area `A` under the status and at the pointer the catalogue gives it.
