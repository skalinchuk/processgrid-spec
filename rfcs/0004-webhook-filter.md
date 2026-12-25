# RFC 0004: `filter` on webhook triggers

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-12
- Decided: 2026-12-12
- Supersedes: —
- Superseded by: —

## Summary

The schema of a `webhook` trigger gains the optional member `filter`, defined exactly as for the other push trigger types `event`, `state` and `channel`: a boolean whole-value expression over the scope `trigger`. The chapter on triggers already says that a webhook MAY have a `filter`; the schema rejected it. Not breaking.

## Motivation

[Triggers](../docs/manifests/trigger.md) says: "`webhook`, `event`, `state` and `channel` MAY have a `filter`", and lists `filter` in the table of the members of a webhook. The schema [`triggers/webhook.schema.json`](../schemas/triggers/webhook.schema.json) did not declare it, and is closed, so a webhook trigger written as the chapter describes was rejected with `PGS005` at `/spec/filter`. An author who wants to start a run only for some requests — a courier posting every delivery, of which only urgent batches need analysis — has to start a run for every request and branch inside the process, which costs a run per ignored request.

## Proposal

### Schemas and profiles

`schemas/triggers/webhook.schema.json` declares `filter: {"$ref": "../trigger.schema.json#/$defs/filter"}`, the same definition that `event`, `state` and `channel` refer to. Nothing else in the schema changes.

### Semantics

The requirement is the chapter's existing text: a `filter` is a boolean whole-value expression over the scope `trigger`, and an event for which it is false starts no run. For a webhook the chapter adds that the filter reads `trigger.payload` with the declared `payload` type, so it is evaluated only for a request that was verified and whose body has that type. Static validation is unchanged: [`PGV023`](../docs/validation.md#pgv023) already requires a trigger's `filter` to be a `bool`, and the context of a webhook already defines the scope `trigger`.

### Conformance

New cases:

- `validation-trigger-webhook-filter`: a webhook with `filter: ${ trigger.payload.urgent }`, a `boolean` of the payload; valid.
- `validation-expression-trigger-webhook-filter-not-a-bool`: `filter: ${ trigger.payload.batch }`, a `string`; `PGV023` at `/spec/filter`, the code `validation-expression-trigger-filter-not-a-bool` expects for an `event`.
- `validation-schema-trigger-webhook-filter-not-an-expression`: `filter: trigger.payload.urgent`, without `${ }`; `PGS014` at `/spec/filter`, as for an event.

No existing case changes its expected result: no case gave a webhook a `filter`.

### Examples

- Valid: [`examples/valid/trigger-webhook/urgent-only.yaml`](../examples/valid/trigger-webhook/urgent-only.yaml).
- Invalid: [`examples/invalid/trigger-webhook/filter-not-an-expression.yaml`](../examples/invalid/trigger-webhook/filter-not-an-expression.yaml), `PGS014` at `/filter`, as [`examples/invalid/trigger-event/filter-not-an-expression.yaml`](../examples/invalid/trigger-event/filter-not-an-expression.yaml).

## Compatibility

Adding an optional property is not breaking ([Schemas](../docs/conventions.md#schemas)): every manifest that was valid stays valid. A webhook trigger with a `filter`, invalid before, becomes valid. An engine of 0.1.0 rejects such a trigger with `PGS005` and fails the two new cases that give one a well-typed or a mistyped filter.

## Alternatives

- **Correct the chapter instead**, so that webhooks have no filter. The chapter's reading is the useful one, and the filter is free for the other push types; there is no reason a webhook should differ.
- **Treat it as a defect without an RFC.** The schema plainly contradicted the chapter, which the RFC process allows to correct as a defect; it is written as an RFC because it changes which manifests a schema accepts and belongs with the other changes of the release.

## Security and privacy

A filter is a pure expression over the verified request; it cannot read anything the `input` of the trigger could not already read. It is evaluated after the signature is verified, so an unverified request never reaches an expression.

## Unresolved questions

None.

## Decision

—
