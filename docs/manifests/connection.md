# Connection

A `Connection` is a typed, configured external system: a model provider, a database, an HTTP interface, a mailbox, an instrument. It names its **connection type**, gives a configuration that is valid against the configuration schema of that type, and names the secrets the type needs by [secret reference](common.md#secret-references). It never holds the value of a secret. Skills and agents do not name connections: they name the connection types they need under local names ([Connections of a skill](skill.md#connections)), and a local name is bound to a `Connection` where the skill or agent is used.

This chapter also defines how a package declares a connection type, and the one built-in type, `model-provider`.

The schema is [`schemas/connection.schema.json`](../../schemas/connection.schema.json). The chapter builds on the [shared definitions](common.md) and is normative: the key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

Examples are in [`examples/valid/connection/`](../../examples/valid/connection) and [`examples/invalid/connection/`](../../examples/invalid/connection).

## Contents

- [The manifest](#the-manifest)
- [Connection types](#connection-types)
- [Declaring a connection type](#declaring-a-connection-type)
- [The model provider](#the-model-provider)
- [Static rules](#static-rules)

## The manifest

```yaml
apiVersion: processgrid/v1alpha1
kind: Connection
metadata:
  name: lims-production
spec:
  type: lab-records/lims
  configuration:
    host: lims.lab.example
    port: 5432
    database: samples
  secrets:
    user:
      secret: lims/user
    password:
      secret: lims/password
```

A connection is not a versioned kind: its `metadata` is [metadata](common.md#metadata) without a required version, and its name identifies it. A connection describes one system in one place, and an environment chooses which connections it uses; a change of configuration is a new connection or a change of the environment, not a new version of something that is called.

| Member of `spec` | Required | Meaning |
| --- | --- | --- |
| `type` | yes | The [connection type](#connection-types). |
| `configuration` | no | The configuration, valid against the configuration schema of the type. When it is left out, it is `{}`. |
| `secrets` | no | A map from the name of a secret that the type declares to a secret reference. |

**Configuration.** The schema of `configuration` depends on the type, so the Connection schema leaves the object open and the check against the configuration schema of the type is a [static rule](#static-rules). The configuration is literal data: `${` in it is not an expression.

**Secrets.** A secret is never a member of `configuration`. Every secret of a connection is given in `secrets`, and every value there MUST be a secret reference; the schema rejects anything else, so a literal secret value is an error of schema validity, wherever the type would place it:

```yaml
secrets:
  password: S3cr3t-value        # rejected: a string where a secret reference is required
```

The keys of `secrets` are the names the type declares for its secrets, written like property names, `^[a-z][A-Za-z0-9]*$`.

## Connection types

A connection type says what kind of system a connection configures, what its configuration is and which secrets it needs. Its name has the form of the [schema](../../schemas/common/connection-type.schema.json):

- A **built-in** type is a [name](common.md#names) without a namespace. The specification defines one, `model-provider` ([The model provider](#the-model-provider)), and keeps every name without a namespace for itself. The built-in types are listed in the machine-readable table [`schemas/common/connection-types.json`](../../schemas/common/connection-types.json), which has the form of the declarations below; where the table and this chapter differ, this chapter is right.
- A type that a **package** declares is written `<package>/<name>`, where `<package>` is the name of the declaring package: `lab-records/lims`. It is at most 127 characters long.

The schema checks the form of a name. Whether the type exists is a static rule: a connection, or a skill's `connections`, MAY name a type that no package declares and still be valid against its schema, and the static rules then report it.

## Declaring a connection type

A package declares its connection types in its `Package` manifest, as a map in the form of [`connection-type-declarations.schema.json`](../../schemas/common/connection-type-declarations.schema.json): from the name of each type to its declaration. Where in the `Package` manifest the map lies is defined by the schema of that kind.

```yaml
lab-records/lims:
  description: The laboratory information management system, a relational database of samples and their results.
  configuration:
    type: object
    properties:
      host:
        type: string
        minLength: 1
      port:
        type: integer
        minimum: 1
        maximum: 65535
      database:
        type: string
        minLength: 1
    required:
      - host
      - database
    additionalProperties: false
  secrets:
    user:
      description: The name of the database user.
      required: true
    password:
      description: The password of the database user.
      required: true
```

| Member of a declaration | Required | Meaning |
| --- | --- | --- |
| `description` | yes | What a connection of the type connects to and what its configuration means. |
| `configuration` | yes | The schema of the configuration, a [type](common.md#types): inline, or a reference to a schema file of the package. |
| `secrets` | no | A map from the name of each secret to its declaration: a `description` and, optionally, `required`, which is `false` when it is left out. |

The members of the configuration are the part of a connection that is not secret; the secrets are declared apart from them, and a connection gives them apart from its configuration. That is how a declaration says which of the values a connection needs are secrets, and it is what lets the schema of a connection reject a literal secret without knowing the type.

- The root of the configuration schema MUST be a closed object, a record with `additionalProperties: false`, so that a secret cannot be written into a configuration under a member the type did not mean for it.
- A configuration schema MUST NOT declare a member whose name is also the name of a secret of the type.
- A package MUST NOT declare a type without a namespace, and MUST NOT declare a type in the namespace of another package.

## The model provider

`model-provider` is the built-in type of a connection through which a [prompt skill](skill.md#prompt) or an [agent](agent.md) calls an AI model. One connection names one model of one provider.

```yaml
apiVersion: processgrid/v1alpha1
kind: Connection
metadata:
  name: assistant-model
spec:
  type: model-provider
  configuration:
    provider: example
    model: example-large-2026-01-15
    endpoint: https://models.example.com/v1
  secrets:
    credentials:
      secret: model-provider/api-key
```

Its configuration schema is [`model-provider-configuration.schema.json`](../../schemas/common/model-provider-configuration.schema.json):

| Member | Required | Meaning |
| --- | --- | --- |
| `provider` | yes | The provider that serves the model, a [name](common.md#names) the engine recognises: a company that offers models, or a server that runs models locally. |
| `model` | yes | The identifier of the model at the provider, exactly as the provider writes it: no whitespace, at most 256 characters. |
| `endpoint` | no | The base URL of the provider, `http://` or `https://`, at most 2048 characters. When it is left out, the engine uses the default endpoint it knows for the provider. |

It has one secret, `credentials`, optional: the credential the provider requires, such as an API key or a token. A provider that needs none, such as a local server, is configured without it.

**Pinning the model.** When the provider offers dated snapshots of a model, `model` MUST name a snapshot, `example-large-2026-01-15`, and not an alias that the provider moves to newer versions, `example-large-latest`, so that the behaviour of a skill or an agent does not change while its manifests stay the same. Only the provider knows which identifiers are snapshots, so an engine cannot check this rule in general; an engine that knows the catalogue of a provider SHOULD report an alias as a warning.

Which providers an engine recognises, and how it speaks to each, is a property of the engine and not of the specification.

## Static rules

The static rules of a connection and of a declaration of a connection type — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern a connection are:

- [PGV037](../validation.md#pgv037) — Connection type is not declared.
- [PGV038](../validation.md#pgv038) — Configuration is not valid for its connection type.
- [PGV039](../validation.md#pgv039) — Secret is not declared by the connection type.
- [PGV040](../validation.md#pgv040) — Required secret is not given.
- [PGV041](../validation.md#pgv041) — Secret does not exist in the secret store.
- [PGV042](../validation.md#pgv042) — Model provider is not known to the engine.
- [PGV071](../validation.md#pgv071) — Declared name is outside the namespace of its package.
- [PGV004](../validation.md#pgv004) — Pattern of a type is outside the portable subset.
- [PGV005](../validation.md#pgv005) — Union of a type is not discriminated.
- [PGV006](../validation.md#pgv006) — Reference of a type does not resolve.
- [PGV007](../validation.md#pgv007) — Recursion of a type is not guarded.
- [PGV008](../validation.md#pgv008) — Required property is not declared.
- [PGV009](../validation.md#pgv009) — Literal value does not have the declared type.
- [PGV010](../validation.md#pgv010) — Bounds of a schema admit no value.
- [PGV011](../validation.md#pgv011) — items false without prefixItems.
- [PGV048](../validation.md#pgv048) — Configuration of a connection type is not a closed record.
- [PGV049](../validation.md#pgv049) — Configuration of a connection type declares a secret.
