# Requests

How a host reads a request to the [control API](../../api/README.md) where the contract alone admits more than one reading, and which error it answers when a request breaks more than one rule. The contract, its parameters and its responses are in [`api/control-api.openapi.yaml`](../../api/control-api.openapi.yaml); the codes of the area `A` are in [the catalogue](../../api/README.md#the-catalogue). This chapter says what a host does where they leave a choice.

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The rules were proposed in [RFC 0010](../../rfcs/0010-host-rules.md). Every rule binds a host.

## Contents

- [Parameters of the query](#parameters-of-the-query)
- [Tasks of a run that has ended](#tasks-of-a-run-that-has-ended)

## Parameters of the query

The value of a parameter of the query is text, and the [request document](../../api/README.md#the-request-document) holds it as text, while the contract gives some parameters a schema of another type, such as the integer `limit`.

**H-REQ-1. The value of a parameter.** A host MUST read the text of a parameter of the query as a value of the type its schema in the contract gives when the text spells one — for `integer`, an optional `-` and decimal digits, read as that integer; for `number`, an optional `-`, decimal digits and an optional fraction; for `boolean`, `true` or `false` — and as the text itself otherwise, and MUST validate that value against the schema of the parameter, by [Bodies and schemas](../../api/README.md#bodies-and-schemas). `limit=0` is therefore the integer 0, below the minimum of `limit` (`PGS016` at `/query/limit`), and `limit=all` is the text `all`, which is not an integer (`PGS002` at `/query/limit`).

This is the reading that a schema of a parameter needs to mean anything for a value that is not text: read as text, every value of `limit` would fail its `type` alike, and its minimum and maximum would never be reached.

## Tasks of a run that has ended

A task of a run that has ended is not open either, so that an action on it breaks two rules of the history at once: the run has ended ([`PGA003`](../../api/README.md#pga003)) and the task is not open ([`PGA004`](../../api/README.md#pga004)).

**H-REQ-2. An ended run first.** A host MUST answer `claimTask`, `delegateTask` and `answerTask` for a task of a run that has ended with `409` and `PGA003` at `/path/runId` alone, whatever the state of the task, and MUST record nothing.

The run is the larger thing: once it has ended no task of it can change, and the one diagnostic tells the client what will not change by waiting.
