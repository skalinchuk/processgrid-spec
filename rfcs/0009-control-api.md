# RFC 0009: The control API

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-23
- Decided: 2026-12-25
- Supersedes: —
- Superseded by: —

## Summary

A contract for the HTTP interface that a host of an engine exposes: applying packages and manifests, validating them, the versions of the registry and their lifecycle, channel pointers, runs, the tasks of human steps, and the endpoints of `api` and `webhook` triggers. It is an OpenAPI 3.1.1 document, [`api/control-api.openapi.yaml`](../api/control-api.openapi.yaml), with a normative chapter, [`api/README.md`](../api/README.md), that states once the rules every operation follows. The conformance suite activates the reserved case type `http` to exercise it.

## Motivation

The specification says what an engine does with manifests and histories, but nothing about how anything outside the engine reaches it. The chapters already name operations that only an interface can carry out — a trigger of the type `api` answers a call ([Trigger](../docs/manifests/trigger.md#api)), a channel pointer is moved and rolled back ([Channels](../docs/versioning.md#channels)), a person claims, delegates and answers a task ([E-HIST-9](../semantics/events.md#the-history)), someone cancels a run or sends it a signal — without saying what the request looks like or how it fails.

A user interface built for one engine therefore cannot drive another. Each host invents its own paths, its own error format and its own pagination, and a client of two hosts writes two clients. A person who answers a task through one host and an AI agent that corrects a manifest through another cannot rely on the same diagnostics, although the specification already has a diagnostic format made for exactly that.

Example: a client asks a host to move the channel `stable` of `sample-intake` in `staging` to a version that is still `draft`. Today nothing says whether the answer is `400`, `409` or `422`, nor what its body is. Under this proposal it is `409` with the body `{"diagnostics": [{"code": "PGV063", "pointer": "/body/version", …}]}`, on every host.

## Proposal

### Schemas and profiles

A new top-level directory, `api/`, holds the contract and its chapter, and is part of the release artefact.

- The contract is OpenAPI 3.1.1 with `jsonSchemaDialect` JSON Schema 2020-12. Every schema of it refers to the schemas of the specification wherever one exists: manifests are envelopes, errors are diagnostics, histories are events, and identifiers, principals, timestamps, digests and pins are the shared values of runs. Every `$ref` MUST resolve inside the specification.
- Errors are diagnostics in the diagnostic format of the specification, in the body `Errors`. Diagnostics about a manifest of the request name it in `source`; every other diagnostic points into the **request document**, `{path, query, headers, body}`.
- A new area of diagnostic codes, `A`, `PGA001`–`PGA012`, reports what a host cannot carry out: a resource that does not exist, a body that is not JSON, a run that has ended, a task that is not open or has a claimant, a principal that may not act on a task or does not exist, a channel without an earlier version, a reused idempotency key, a webhook signature that does not verify, and the two outcomes of the authentication hook. The other errors reuse the codes of the rules they break: `S` for schema violations, and `PGV059`, `PGV061` and `PGV063` for the registry.
- Authentication is a hook of the host: the contract declares a security scheme, `hostAuthentication`, as a placeholder the host replaces, and requires that every request be authenticated as a principal. It does not define how.
- Pagination by an opaque cursor (`cursor`, `limit`, `nextCursor`) and the header `Idempotency-Key` are specified once in the chapter and used by every list and by every operation that changes state.
- Every list has a fixed order, and every representation of a run or a task is read from its history, so that two hosts answer the same request about the same state with the same body.
- The contract carries the operations and the states of the lifecycle of a version, not the conditions of its transitions, which a later chapter on hosts will write.

The checker gains `pgspec api` and a new area of findings, `O`: the contract validates as OpenAPI 3.1.1 (by `openapi-spec-validator`, pinned in the lockfile of the tools, reading referenced files only from the repository), every reference resolves inside the specification, and every operation has an `operationId`, a success response and an error response that carries the error body; operations that change state take the idempotency key, lists take the cursor and the limit, and every schema, property and parameter is described and every object closed or stated open.

### Semantics

None. Every operation that records an event records the external event of that name under the rules of the history ([E-HIST-6](../semantics/events.md#the-history) to [E-HIST-9](../semantics/events.md#the-history)); a run started through the API records the trigger type `control-api`.

### Conformance

The reserved case type `http` is activated ([conformance/README.md](../conformance/README.md#http)): a case gives the state a host starts from — manifests, the registry with the lifecycle state of each version and the moves of channels, the secrets and principals of environments, and the histories of runs — and a sequence of requests; it expects, for each, the status, a subset of the header fields and the body, by equality of JSON data, by a schema, or by its diagnostics compared as in a validation case. Every operation of the contract has at least one case that succeeds and one that fails. A request marked `outsideContract` tests that a host rejects what the contract does not admit; every other request, and every expected body compared as JSON data, validates against the contract, which the checker checks.

### Examples

A request that moves a channel to a draft version:

```json
{"method": "PUT", "path": "/environments/staging/channels/process/sample-intake/stable", "body": {"version": "1.1.0"}}
```

is answered `409` with:

```json
{"diagnostics": [{"code": "PGV063", "severity": "error", "pointer": "/body/version", "message": "The channel may not point to a draft version."}]}
```

## Compatibility

Nothing that exists changes meaning: the contract adds a directory, a code area and a command of the checker. Activating the case type `http` is an addition to the case format that an existing runner has to implement before it runs the suite of the release that contains it, and is therefore a breaking change for runners, released in the next minor version.

## Alternatives

- **No contract; each host defines its own.** Leaves the problem of the motivation as it is.
- **A contract in prose only.** Cannot be checked, and every client would transcribe it into its own schemas.
- **RFC 9457 problem details for errors.** A second error format beside the diagnostics, which already carry the code, the place and the fix that an agent needs; a host would translate between them.
- **One operation per mode of an `api` trigger.** The mode is a property of the trigger, not a choice of the caller; one endpoint whose response follows the mode keeps triggers replaceable without changing clients.

## Security and privacy

The contract lets a client change the registry, move channels, start and cancel runs and answer tasks. Who may do which is the host's decision, behind the authentication hook; the contract only requires that every request be authenticated as a principal and that the rules of the history on tasks hold whatever the host allows. Webhook endpoints are not behind the hook and rely on the signature of their trigger, which a host verifies before it reads the body. Secrets are never part of a body: an environment names them. Idempotency keys are remembered with the identity of the request they belong to — its operation, path, body and principal, and the header fields that change what it does, such as the callback of a trigger call or the header fields a webhook's filter or input reads — so that a key cannot replay another principal's request, nor a request whose effects differ; a request is compared with the remembered one only after it is authenticated or its signature verifies, so that a retry with a bad signature is never answered with a replay. A callback is an absolute `https` URL that the host's delivery policy admits.

## Unresolved questions

- Resolved after acceptance: whether conformance to a version that contains `http` cases is claimed by an engine used as a library, which has no HTTP interface, or only by a host. A claim has a scope: as an engine, every active case except the `http` cases, or as a host, every active case ([The scope of a claim](../conformance/README.md#the-scope-of-a-claim)).
- The conditions of the transitions of the lifecycle and the record of a transition as the API exposes it, left to the chapter on hosts.
- How a host lists triggers and environments, and whether the contract should cover the evaluation suites.
- The code of a cursor that the host did not give or no longer accepts. [Pagination](../api/README.md#pagination) fixes `400` at `/query/cursor`, not the code. Proposed: a new code of the area `A`, "Cursor is not accepted", with that status and pointer. No case asserts a code for it.
- The state of a run in the answer that starts it — `startRun`, or a call of an `async` trigger — when the run ends at once. Proposed: the state the history has when the host writes the answer, which may be `running` or a final state; a client that needs the result reads it with `getRun`. Every case that asserts the state starts a run that waits for a person.
- Where the warning `PGV064` of a pointer to a deprecated version goes in the answer of `moveChannel` and `rollBackChannel`, whose body `Channel` has no member for diagnostics. Proposed: a member `diagnostics` of severity `warning` and `info` in that answer, as in the result of an apply. No case moves a channel to a deprecated version.
- The pin of a process that belongs to no package. `applyManifests` admits such a process, but the pin of the process of a run requires `package`. Proposed: a pin without `package` for a version applied without one. No case starts a run of such a version.

## Decision

Filled in by the maintainer when the RFC is accepted or rejected.
