# Package

A **package** is a directory of manifests and the files they refer to, distributed and versioned as one unit. Its root holds the descriptor `processgrid.yaml`, a manifest of the kind `Package`, and, once its dependencies have been resolved, the lockfile `processgrid.lock`. The schemas are [`package.schema.json`](../../schemas/package.schema.json) for the descriptor and [`lockfile.schema.json`](../../schemas/lockfile.schema.json) for the lockfile.

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. It builds on the [shared definitions](common.md) and on [Versions of manifests](../versioning.md), which defines the digests the lockfile records. The examples come from the laboratory of the other chapters; complete descriptors and lockfiles are in [`examples/valid/package/`](../../examples/valid/package/) and [`examples/valid/lockfile/`](../../examples/valid/lockfile/).

## Contents

- [The descriptor](#the-descriptor)
- [The manifests of a package](#the-manifests-of-a-package)
- [Dependencies](#dependencies)
- [Exports and resolution of references](#exports-and-resolution-of-references)
- [Extension points](#extension-points)
- [The lockfile](#the-lockfile)
- [Static rules](#static-rules)

## The descriptor

`Package` is a versioned kind: `metadata.name` is the name of the package and `metadata.version` its version. The descriptor MUST be the file `processgrid.yaml` at the root of the package, and the root holds exactly one descriptor. Every member of `spec` is optional.

```yaml
apiVersion: processgrid/v1alpha1
kind: Package
metadata:
  name: lab-analysis
  version: 1.4.0
  description: Intake, weighing and analysis of laboratory samples.
spec:
  manifests:
    - skills
    - processes
  dependencies:
    lab-instruments: ^2.3
    lab-units: ~1.0.4
  exports:
    processes:
      - sample-intake
      - batch-analysis
    skills:
      - weigh-sample
  effects:
    lab-analysis/report.file:
      description: File a finished report in the archive of the laboratory, where it can no longer be changed.
```

| Member of `spec` | Meaning |
| --- | --- |
| `manifests` | Where the manifests of the package are. |
| `dependencies` | The packages it depends on, each with a range of versions. |
| `exports` | Which of its manifests other packages may use. |
| `effects` | The effects it declares, in the form of [`effect-declarations.schema.json`](../../schemas/common/effect-declarations.schema.json). |
| `triggerTypes` | The trigger types it declares, in the form of [`trigger-type-declarations.schema.json`](../../schemas/common/trigger-type-declarations.schema.json). |
| `connectionTypes` | The connection types it declares, in the form of [`connection-type-declarations.schema.json`](../../schemas/common/connection-type-declarations.schema.json). |
| `adapters` | The [adapters](#adapters) it declares for `remote` skills. |

The version of a package and the versions of the manifests in it are independent of each other. A package version is immutable like every other version: the [digest of the package](../versioning.md#the-digest-of-a-package) is its identity, and [Immutability](../versioning.md#immutability) applies to it unchanged.

## The manifests of a package

`manifests` lists paths relative to the root of the package, each either a file that holds one manifest or a directory: every file under a listed directory, at any depth, whose name ends in `.yaml` or `.yml` is a manifest. A manifest written in JSON is listed by its own path. Without `manifests`, the root of the package is the one directory, and the descriptor is not counted among the manifests it finds. A path is made of segments of letters, digits, `.`, `_` and `-`, each beginning with a letter, a digit or `_`, so it can neither climb out of the package nor name a hidden file. These are the only paths of a package written from its root: a [file reference](common.md#file-references) in a manifest, the entry module `source.file` of a [code skill](skill.md#code) included, is written from the directory of the manifest.

A package can lie inside the directory of another. A directory below the root whose file `processgrid.yaml` is a manifest of the kind `Package` is the root of a package of its own, and everything below it belongs to that package and not to the one around it: none of it is a manifest or a file of the package around it, even where a path of `manifests` leads there. A file `processgrid.yaml` below the root that cannot be [read](common.md#reading-a-manifest) as a manifest, or that is a manifest of another kind, makes no root: it is a file of the package around it and is read as a file of manifests wherever it lies, and the files beside it belong to the package around it too.

Every manifest of a package has one of the kinds `Skill`, `Agent`, `Process`, `Trigger`, `Connection`, `Environment`, `EvalSuite` and `Policy`; a package does not contain another `Package` manifest, and a package inside its directory is not part of it. A package MAY hold several versions of the same manifest.

## Dependencies

`dependencies` maps the name of each package depended on to a [version range](common.md#version-ranges): `lab-instruments: ^2.3`. A package depends on a package only by its name and a range; where a package is fetched from is outside this specification.

The **dependency graph** of a package is the package, the packages it depends on, the packages they depend on, and so on. A package MUST NOT depend on itself, directly or through other packages: the graph has no cycle.

**Selection.** Each package of the graph is present in exactly one version, selected for the whole graph: the highest version, by precedence, that satisfies every range on that package in the descriptors of the selected versions of the other packages. When no available version satisfies them all, the dependencies cannot be resolved, and that is an error that names the package and the ranges. A range admits a pre-release only as [version ranges](common.md#version-ranges) define it.

Selection is done when the lockfile is written. Once it exists, the versions it records are used as long as they still satisfy the ranges; a later version is selected only when the lockfile is written again, so that the same package always resolves to the same content until its author decides otherwise.

## Exports and resolution of references

`exports` lists, by kind, the names of the manifests that other packages may use: `skills`, `agents`, `processes`, `connections` and `evalSuites`. Every version of an exported manifest that the package holds is exported. A manifest that is not exported is private to its package.

A `Trigger`, an `Environment` and a `Policy` cannot be exported, and the schema has no member for them. Each of them applies to the deployment of its own package — a trigger starts runs of a process, an environment binds what runs there, a policy decides what is promoted into an environment — and no manifest of another package refers to one of them. A package that wants the same trigger, environment or policy as another writes its own.

A manifest of a package can see the manifests of its own package, all of them, and the exported manifests of the packages its package depends on directly; it cannot see a package that is only a dependency of a dependency. A [reference](common.md#references-to-manifests) `name@range` in a position that requires a kind resolves among the manifests of that kind and name that the manifest can see:

- When manifests of that kind and name are visible from more than one package, the reference is ambiguous, and that is an error.
- Otherwise it resolves to the highest version, by precedence, that satisfies the range.

A reference that resolves to a manifest of another package is recorded in the lockfile with the version and digest it resolves to. A reference inside one package is not recorded: the digest of the package already covers it.

## Extension points

A package extends what the core defines in four ways, each declared in its descriptor, each named in the namespace of the package — the name of the package, `/` and a local name — so that two packages never declare the same name and no package can redefine what the core defines:

- **Effects**, in `effects`: the rules are in [Effects of packages](common.md#effects-of-packages).
- **Trigger types**, in `triggerTypes`: the rules are in [Trigger types of packages](trigger.md#trigger-types-of-packages).
- **Connection types**, in `connectionTypes`: the rules are in [Declaring a connection type](connection.md#declaring-a-connection-type).
- **Adapters**, in `adapters`: the rules are in [Adapters](#adapters) below.

A declaration is visible to the manifests of the declaring package and of every package that depends on it directly.

### Adapters

An **adapter** is the part of an engine that calls one kind of external endpoint for a [`remote` skill](skill.md#remote), such as a server of a tool protocol or an HTTP interface described by a document. A package declares its adapters in `adapters`, a map from the name of each adapter, `<package>/<name>`, to its declaration:

```yaml
adapters:
  lab-tools/tool-protocol:
    description: Calls one operation of a server of the tool protocol with the input of the skill as its arguments, and returns the result of the operation as the output.
    configuration:
      type: object
      properties:
        operation:
          type: string
          minLength: 1
      required:
        - operation
      additionalProperties: false
```

| Member of a declaration | Required | Meaning |
| --- | --- | --- |
| `description` | yes | What kind of endpoint the adapter calls, how it maps the input and the output of a skill onto a call, and what its configuration means. |
| `configuration` | yes | The schema of the `configuration` that a remote skill gives the adapter, a [type](common.md#types): inline, or a reference to a schema file of the package. |

- The name of an adapter MUST be in the namespace of the declaring package ([PGV071](../validation.md#pgv071)).
- The root of the configuration schema MUST be a closed object, a record with `additionalProperties: false` ([PGV121](../validation.md#pgv121)), so that what a skill writes in its configuration is checked member by member; a configuration never holds a secret, which comes from the connection of the endpoint.
- A [remote skill](skill.md#remote) names a declared adapter in its `adapter`, and its `configuration` is checked against the configuration schema of that adapter; the rules are stated there.

The declaration names and describes the adapter; the code that implements it belongs to the engine, or is installed into it, as the engine defines. An engine that has no implementation of an adapter cannot run the skills that use it.

## The lockfile

The lockfile `processgrid.lock` lies at the root of the package beside the descriptor. It is a YAML document, read by the same rules as a [manifest](common.md#reading-a-manifest), but it is not a manifest: it has no envelope and no kind. It pins every package of the dependency graph, and every reference from a manifest of one package to a manifest of another, to a content digest.

```yaml
lockfileVersion: 1
package: lab-analysis
packages:
  lab-instruments:
    version: 2.3.1
    digest: sha256:9b1d6e0f2c4a8d3e7f5b1a9c2e6d4f8a0b3c5e7d9f1a2b4c6d8e0f1a3b5c7d9e
    dependencies:
      lab-units: 1.0.6
  lab-units:
    version: 1.0.6
    digest: sha256:2f4e6a8c0b1d3f5a7c9e1b3d5f7a9c0e2b4d6f8a1c3e5b7d9f0a2c4e6b8d0f1a
references:
  - from: lab-analysis
    kind: Skill
    reference: centrifuge-run@^3.1
    package: lab-instruments
    version: 3.2.0
    digest: sha256:7c3e5a1f9b2d4c6e8a0f1b3d5c7e9a2b4d6f8c0e1a3b5d7f9c2e4a6b8d0f3a5c
```

| Member | Meaning |
| --- | --- |
| `lockfileVersion` | The version of the lockfile format: `1`. |
| `package` | The name of the package whose root holds the lockfile. |
| `packages` | Every package of the dependency graph but the package itself: its selected `version`, its [package digest](../versioning.md#the-digest-of-a-package) in `digest`, and in `dependencies` the version selected for each of its direct dependencies. |
| `references` | Every reference made by a manifest of a package of the graph, the package itself included, that resolves to a manifest of another package: the package it is written in (`from`), the `kind` of the manifest it resolves to, the `reference` as written, and the `package`, `version` and [manifest digest](../versioning.md#the-digest-rule) it resolves to. |

Every entry of `packages` and of `references` MUST have a digest; an entry without one is rejected by the schema.

`kind` is the kind of the manifest a reference resolves to, not the kind its position names. A reference in a position where an [agent or a process may stand in the place of a skill](skill.md#agents-and-processes-as-skills) resolves statically to exactly one manifest, and is recorded with its kind: `Agent` when it resolves to an agent, `Process` when it resolves to a process, `Skill` only when it resolves to a skill. A reference written the same way, from the same package, in a position that names a process and in a position that names a skill resolves to the same process in both, and is recorded once.

A lockfile matches its package only when it records the graph as it resolves, and nothing else. Resolving every reference of every manifest of the graph by [Exports and resolution of references](#exports-and-resolution-of-references) gives the references that lead to a manifest of another package; `references` holds exactly one entry for each of them, with the `package`, `version` and digest of the manifest it resolves to. A reference without an entry, an entry that no manifest of the graph makes, and an entry with another package or version are errors ([PGV073](../validation.md#pgv073)); so is an entry recorded twice ([PGV074](../validation.md#pgv074)), and a digest, of a package or of a manifest, that is not the digest of that content ([PGV075](../validation.md#pgv075)). A reference to a private manifest of a dependency, or to a manifest of a package that is only a dependency of a dependency, resolves to nothing, so no entry can record it.

- When a lockfile is present, an engine MUST verify the digest of every package it obtains against the lockfile, and MUST reject a package whose content has another digest.
- When a run starts, an engine MUST pin every reference of the version it runs to the digest the lockfile records, as [Channels](../versioning.md#channels) requires; a run never resolves a range against what happens to be available at the time.
- A run records each resolution with the same identity as an entry of `references`: the package whose manifest wrote the reference (`from`), the reference, the kind, and the `package`, version and digest it resolved to ([I-RUN-1](../../semantics/interpreter.md#run-start)). A reference inside one package, which the lockfile does not record, is recorded in the run as well, with that package as both `from` and `package`. Because the graph holds one version of each package, the name of a package is enough to identify it, and a name that two packages of the graph both use privately resolves, for each of them, to its own manifest.
- A lockfile is written by tooling and is not edited by hand. Writing it again selects versions anew and is the only way in which the content a package resolves to changes.

## Static rules

The static rules of a package and its lockfile — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern a package are:

- [PGV065](../validation.md#pgv065) — Package descriptor is misplaced.
- [PGV066](../validation.md#pgv066) — Path of manifests does not exist.
- [PGV001](../validation.md#pgv001) — File is not one YAML document.
- [PGV067](../validation.md#pgv067) — Package depends on itself.
- [PGV068](../validation.md#pgv068) — Dependencies cannot be resolved.
- [PGV069](../validation.md#pgv069) — Export names no manifest of the package.
- [PGV070](../validation.md#pgv070) — Two packages export the same manifest.
- [PGV071](../validation.md#pgv071) — Declared name is outside the namespace of its package.
- [PGV121](../validation.md#pgv121) — Configuration of an adapter is not a closed record.
- [PGV072](../validation.md#pgv072) — Package contains a symbolic link.
- [PGV018](../validation.md#pgv018) — File reference leads outside the package.
- [PGV073](../validation.md#pgv073) — Lockfile does not match the package.
- [PGV074](../validation.md#pgv074) — Reference is recorded twice in the lockfile.
- [PGV075](../validation.md#pgv075) — Digest in the lockfile does not match the content.
