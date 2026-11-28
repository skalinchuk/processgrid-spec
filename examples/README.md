# Examples

Example documents for each schema: manifests, and documents of the other formats the specification defines. The examples show how the schemas are used and are checked against them: every valid example must pass its schema, and every invalid example must fail in exactly the way it records.

## Contents

| Name | Schema | Examples |
| --- | --- | --- |
| `diagnostic` | [`schemas/common/diagnostic.schema.json`](../schemas/common/diagnostic.schema.json) | [valid](valid/diagnostic), [invalid](invalid/diagnostic) |
| `envelope` | [`schemas/common/envelope.schema.json`](../schemas/common/envelope.schema.json) | [valid](valid/envelope), [invalid](invalid/envelope) |
| `metadata` | [`schemas/common/metadata.schema.json`](../schemas/common/metadata.schema.json) | [valid](valid/metadata), [invalid](invalid/metadata) |
| `versioned-metadata` | [`schemas/common/versioned-metadata.schema.json`](../schemas/common/versioned-metadata.schema.json) | [valid](valid/versioned-metadata), [invalid](invalid/versioned-metadata) |
| `name` | [`schemas/common/name.schema.json`](../schemas/common/name.schema.json) | [valid](valid/name), [invalid](invalid/name) |
| `version` | [`schemas/common/version.schema.json`](../schemas/common/version.schema.json) | [valid](valid/version), [invalid](invalid/version) |
| `version-range` | [`schemas/common/version-range.schema.json`](../schemas/common/version-range.schema.json) | [valid](valid/version-range), [invalid](invalid/version-range) |
| `manifest-reference` | [`schemas/common/manifest-reference.schema.json`](../schemas/common/manifest-reference.schema.json) | [valid](valid/manifest-reference), [invalid](invalid/manifest-reference) |
| `type-reference` | [`schemas/common/type-reference.schema.json`](../schemas/common/type-reference.schema.json) | [valid](valid/type-reference), [invalid](invalid/type-reference) |
| `expression` | [`schemas/common/expression.schema.json`](../schemas/common/expression.schema.json) | [valid](valid/expression), [invalid](invalid/expression) |
| `template` | [`schemas/common/template.schema.json`](../schemas/common/template.schema.json) | [valid](valid/template), [invalid](invalid/template) |
| `plain-path` | [`schemas/common/plain-path.schema.json`](../schemas/common/plain-path.schema.json) | [valid](valid/plain-path), [invalid](invalid/plain-path) |
| `effect` | [`schemas/common/effect.schema.json`](../schemas/common/effect.schema.json) | [valid](valid/effect), [invalid](invalid/effect) |
| `effect-declarations` | [`schemas/common/effect-declarations.schema.json`](../schemas/common/effect-declarations.schema.json) | [valid](valid/effect-declarations), [invalid](invalid/effect-declarations) |
| `duration` | [`schemas/common/duration.schema.json`](../schemas/common/duration.schema.json) | [valid](valid/duration), [invalid](invalid/duration) |
| `secret-reference` | [`schemas/common/secret-reference.schema.json`](../schemas/common/secret-reference.schema.json) | [valid](valid/secret-reference), [invalid](invalid/secret-reference) |
| `file-reference` | [`schemas/common/file-reference.schema.json`](../schemas/common/file-reference.schema.json) | [valid](valid/file-reference), [invalid](invalid/file-reference) |
| `conformance-case` | [`conformance/case.schema.json`](../conformance/case.schema.json) | [valid](valid/conformance-case), [invalid](invalid/conformance-case) |
| `conformance-result` | [`conformance/result.schema.json`](../conformance/result.schema.json) | [valid](valid/conformance-result), [invalid](invalid/conformance-result) |

The examples of conformance cases are examples of the case format, with synthetic content. They are not cases of the conformance suite, and no engine runs them.

There are no examples of whole manifests yet; the examples of the shared definitions show the parts of manifests that every kind uses, taken from one laboratory that receives, weighs and analyses samples.

## Layout

```text
examples/
  valid/<schema-name>/      documents that the schema accepts
  invalid/<schema-name>/    documents that the schema rejects
```

`<schema-name>` is a name listed in `schemas/index.json`, by convention the schema file's name without `.schema.json`.

## What belongs here

- **Valid examples** in `valid/<schema-name>/`: complete documents that are accepted. They are small and each shows one feature or one typical use.
- **Invalid examples** in `invalid/<schema-name>/`: documents that are rejected, each wrong in exactly one way.
- **A sidecar for every invalid example.** The sidecar is a file next to the example, named after the example file with the suffix `.expected.json`. It lists every diagnostic the example must produce: the diagnostic `code` and the JSON `pointer` ([RFC 6901](https://www.rfc-editor.org/rfc/rfc6901)) to the place in the document where it is reported. The checker compares both, as a set: a missing or an extra diagnostic is a failure.

```text
examples/invalid/process/missing-name.yaml
examples/invalid/process/missing-name.yaml.expected.json
```

```json
[
  {
    "code": "PGS001",
    "pointer": "/metadata"
  }
]
```

`<schema-name>` is mapped to its schema file by `schemas/index.json`. The rules the checker applies, including which pointer is reported for each kind of violation, are in [`tools/README.md`](../tools/README.md).

## What does not belong here

- An invalid example without a sidecar, or one that is wrong in several ways at once.
- Cases that test what happens at run time. They belong in [`conformance/`](../conformance/README.md).
- Large, realistic processes used to measure models. They belong in [`benchmarks/`](../benchmarks/README.md).
- Real data: no real names, addresses, credentials or endpoints.
