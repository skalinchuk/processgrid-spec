# Examples

Example manifests for each schema. The examples show how the schemas are used and are checked against them: every valid example must pass its schema, and every invalid example must fail in exactly the way it records.

There are no examples yet.

## Layout

```text
examples/
  valid/<schema-name>/      manifests that the schema accepts
  invalid/<schema-name>/    manifests that the schema rejects
```

`<schema-name>` is the name of the schema file without its extension.

## What belongs here

- **Valid examples** in `valid/<schema-name>/`: complete manifests that are accepted. They are small and each shows one feature or one typical use.
- **Invalid examples** in `invalid/<schema-name>/`: manifests that are rejected, each wrong in exactly one way.
- **A sidecar for every invalid example.** The sidecar is a file next to the example, with the same base name and the suffix `.expected.yaml`, that records the diagnostic the example must produce: the diagnostic `code` and the JSON `pointer` ([RFC 6901](https://www.rfc-editor.org/rfc/rfc6901)) to the place in the manifest where it is reported.

```text
examples/invalid/process/missing-name.yaml
examples/invalid/process/missing-name.expected.yaml
```

```yaml
code: <diagnostic-code>
pointer: /metadata/name
```

## What does not belong here

- An invalid example without a sidecar, or one that is wrong in several ways at once.
- Cases that test what happens at run time. They belong in [`conformance/`](../conformance/README.md).
- Large, realistic processes used to measure models. They belong in [`benchmarks/`](../benchmarks/README.md).
- Real data: no real names, addresses, credentials or endpoints.
