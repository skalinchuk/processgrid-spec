# Versions of manifests

How a version of a manifest is identified, why it never changes once it is applied, how a new version is checked against the one before it, the states a version passes through, and how the channels of an environment select the version that runs. Packages, their dependencies and the lockfile build on this chapter and are described in [Package](manifests/package.md); the channel pointers themselves are members of the [Environment](manifests/environment.md).

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. It builds on the [shared definitions](manifests/common.md). The version of the specification itself and the API version of manifests are a different matter, described in the [conventions](conventions.md#versioning).

The examples come from the laboratory of the other chapters.

## Contents

- [Identity](#identity)
- [The digest rule](#the-digest-rule)
- [Worked examples](#worked-examples)
- [Immutability](#immutability)
- [Compatibility](#compatibility)
- [Lifecycle](#lifecycle)
- [Channels](#channels)
- [Static rules](#static-rules)

## Identity

The versioned kinds are `Skill`, `Agent`, `Process` and `Package`. A version of a manifest of a versioned kind has two identities:

- its **version**, the [semantic version](manifests/common.md#versions) in `metadata.version`: the contract its author offers to people, saying how it relates to the versions before it;
- its **digest**, computed from its content by [the digest rule](#the-digest-rule): what the version is.

The digest is the truth. Whatever pins a version — a [lockfile](manifests/package.md#the-lockfile), a run that has started, the record of a gate — pins its digest, and the version number is only a name for it. Two manifests with the same digest are the same manifest, wherever they come from; two with different digests are different, whatever version they carry.

A manifest of a kind that is not versioned has a digest too, by the same rule, and a run or a gate result that depends on it, such as a result of an [`EvalSuite`](manifests/eval-suite.md), records it.

Two versions of a manifest whose version numbers differ only in build metadata, `1.4.0+a` and `1.4.0+b`, have the same precedence; they are the same version for every rule of this chapter.

## The digest rule

The digest of a manifest is the SHA-256 hash of the canonical JSON of its **digest document**. The rule has three parts: what the digest document holds, how it is made canonical, and how it is hashed.

### The digest document

The digest document of a manifest is a JSON object with exactly two members:

| Member | Value |
| --- | --- |
| `manifest` | The data of the manifest: the JSON value the manifest stands for once it is [read](manifests/common.md#reading-a-manifest). |
| `files` | An object with a member for every file the manifest refers to: the key is the path of the file, the value its file digest. It is the empty object when the manifest refers to no file. |

**The manifest.** The whole data of the manifest is included: `apiVersion`, `kind`, every member of `metadata` — `description` and `labels` included — and `spec`. Nothing in it is left out, so that whatever a person reviewed is what the digest identifies; a change of a label or of a description is a change of the manifest. What is not in the data does not count: comments, indentation, the order of the members of a mapping, the quoting of strings, the spelling of a number (`0.50` and `5e-1` are the same number), anchors and aliases (an alias counts as the value it names), the choice between YAML and JSON, and the name and location of the file that holds the manifest.

**The files.** A manifest refers to a file of its package in two ways: by a [file reference](manifests/common.md#file-references), and by a reference to a schema file in a [type position](manifests/common.md#types). Every file it refers to in either way, and every schema file that such a schema file refers to in turn, is a member of `files`, once, however often it is referred to.

- The key is the path of the file relative to the directory that holds the manifest, with `/` as separator, in the form a file reference has: `prompts/classify-sample.md`, `../shared/types/sample.schema.json`. A path that a schema file holds is resolved against the directory of that schema file and then written relative to the directory of the manifest. A fragment such as `#/$defs/WeighedSample` is not part of the key.
- The value is the **file digest**: `sha256:` followed by the SHA-256 hash, in lower-case hexadecimal, of the exact bytes of the file. The bytes are not normalised: a file with other line endings, another encoding or a final newline more is another file.

**Code artifacts.** A kind whose manifests have an implementation that is not itself a manifest, such as the code of a skill, defines in its chapter how the manifest names it. An implementation that is a file of the package is named by a file reference and enters the digest as a file. An implementation that lies outside the package MUST be named by a digest of its content written in the manifest, so that it enters the digest as part of the manifest data. For a [code skill](manifests/skill.md#code) this means: the entry module in `source.file` and every file in `source.include` are files the manifest refers to, keyed by their paths like those of file references; the `artifact.digest` of an artifact outside the package is a string of the manifest data. Changing a byte of the code, or the digest of the artifact, therefore changes the digest of the skill, and a run that pins the skill pins its code.

**What is not included.** The digest of a manifest does not cover the manifests it refers to with `name@range`: the reference enters as the string it is written as. Which version a reference selects, and that version's digest, are fixed by the lockfile and, for a run, when the run starts. Secrets are named and never written, so only their names enter the digest.

### Canonical JSON

The digest document is serialised by the JSON Canonicalization Scheme of [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785) and encoded in UTF-8, without a byte order mark and without a final newline. For the values a manifest holds this means:

- No whitespace between tokens.
- The members of every object are sorted by their names, compared as sequences of UTF-16 code units. For names made of ASCII characters only, as every name a schema of this specification defines is, that is the order of the characters' codes: upper-case letters before lower-case ones, `$ref` before `additionalProperties`.
- A string is written between `"` with exactly these characters escaped: `"` as `\"`, `\` as `\\`, U+0008, U+0009, U+000A, U+000C and U+000D as `\b`, `\t`, `\n`, `\f` and `\r`, and every other character below U+0020 as `\u` and four lower-case hexadecimal digits. Every other character, `/` and the characters beyond ASCII included, is written as itself.
- `true`, `false` and `null` are written as such.
- A number is written as RFC 8785 writes the IEEE 754 double-precision value nearest to it: an integer of magnitude below 10<sup>21</sup> in plain digits, `1.0` as `1`, `0.50` as `0.5`, `1e2` as `100`, `1e-7` as `1e-7`.

RFC 8785 serialises numbers as double-precision values, and a manifest keeps every number exactly. A manifest MUST therefore hold only numbers that survive the round trip: numbers whose value equals the value of the text RFC 8785 writes for them. `0.1`, `2.5` and `9007199254740992` survive it; `9007199254740993` does not, because it would be written as `9007199254740992`, and neither does `0.10000000000000000001`. A manifest that holds a number that does not survive the round trip has no digest and is rejected, so that two different manifests never share a digest.

### The hash

The digest is `sha256:` followed by the SHA-256 hash ([FIPS 180-4](https://csrc.nist.gov/pubs/fips/180-4/upd1/final)) of the canonical bytes, written as 64 lower-case hexadecimal digits.

The same hash of the canonical JSON of a value is the **digest of a JSON value**, without a digest document around it; an [environment](manifests/environment.md#payload-capture) records it in place of a payload it does not keep.

### The digest of a package

The digest of a package is computed by the same rule, with the descriptor `processgrid.yaml` as the manifest and every file of the package in `files`, keyed by its path relative to the root of the package. The files of a package are the regular files under its root, at any depth, except those of a [package inside its directory](manifests/package.md#the-manifests-of-a-package), the descriptor itself, the lockfile `processgrid.lock`, and every file with a segment of its path that begins with `.`, such as `.git/config`. The digest of a package therefore covers every manifest of the package and every file they refer to.

## Worked examples

The first two examples digest a version of the process `check-sample-mass`, which decides whether a sample is heavy enough to analyse; the third digests a code skill whose code is files of its package. The examples are checked: a test of the checker reads the manifests and files below, computes their digests by the rule, and compares the results with what is shown.

### A manifest without files

The manifest, as its author wrote it:

<!-- digest-example-1 manifest -->
```yaml
apiVersion: processgrid/v1alpha1
kind: Process
metadata:
  name: check-sample-mass
  version: 1.0.0
  labels:
    bench: b-12
spec:
  # The smallest mass the balance can weigh is part of the type.
  input:
    type: object
    properties:
      grams:
        type: number
        minimum: 0.50
    required: [grams]
    additionalProperties: false
  output:
    type: object
    properties:
      enough:
        type: boolean
    required: [enough]
    additionalProperties: false
  start: decide
  steps:
    decide:
      kind: end
      output:
        enough: ${ input.grams >= 2.5 }
```

Step by step:

1. Reading the YAML gives the data of the manifest. The comment is gone; the flow sequences `[grams]` and `[enough]` are lists of one string; `0.50` is the number one half; `${ input.grams >= 2.5 }` is a string like any other.
2. The manifest refers to no file, so `files` is the empty object, and the digest document is `{"manifest": <the data>, "files": {}}`.
3. Canonical JSON sorts the members: `files` before `manifest`; in `metadata`, `labels`, `name`, `version`; in each type, `additionalProperties`, `properties`, `required`, `type`. `0.50` is written `0.5`. The label stays: labels are part of the manifest.

The canonical bytes, in one line:

<!-- digest-example-1 canonical -->
```json
{"files":{},"manifest":{"apiVersion":"processgrid/v1alpha1","kind":"Process","metadata":{"labels":{"bench":"b-12"},"name":"check-sample-mass","version":"1.0.0"},"spec":{"input":{"additionalProperties":false,"properties":{"grams":{"minimum":0.5,"type":"number"}},"required":["grams"],"type":"object"},"output":{"additionalProperties":false,"properties":{"enough":{"type":"boolean"}},"required":["enough"],"type":"object"},"start":"decide","steps":{"decide":{"kind":"end","output":{"enough":"${ input.grams >= 2.5 }"}}}}}}
```

4. Their SHA-256 hash gives the digest:

<!-- digest-example-1 digest -->
```text
sha256:c5f59dff87d0b65a1a720f1e63c0aafb2dfcd56bd84120fac0cb177368e0c5a0
```

Removing the label gives another digest. Indenting the manifest otherwise, reordering its members or writing it in JSON gives the same one.

### A manifest with a type in a file

Version 1.1.0 keeps its output type in a schema file of the package, `types/verdict.schema.json` beside the manifest, and its author writes the members in another order and the input type in flow style:

<!-- digest-example-2 manifest -->
```yaml
apiVersion: processgrid/v1alpha1
kind: Process
metadata:
  version: 1.1.0
  name: check-sample-mass
spec:
  start: decide
  input: {type: object, properties: {grams: {type: number, minimum: 5e-1}}, required: [grams], additionalProperties: false}
  output:
    $ref: types/verdict.schema.json
  steps:
    decide:
      kind: end
      output:
        enough: ${ input.grams >= 2.5 }
```

The file `types/verdict.schema.json` holds exactly these lines, each ended by a line feed:

<!-- digest-example-2 file types/verdict.schema.json -->
```json
{
  "type": "object",
  "properties": {
    "enough": {
      "type": "boolean"
    }
  },
  "required": [
    "enough"
  ],
  "additionalProperties": false
}
```

Step by step:

1. The output type is a reference to a schema file, so the file enters `files` under the path `types/verdict.schema.json`. The file refers to no other file.
2. The file digest is the hash of the file's bytes as they are, not of its canonical JSON:

<!-- digest-example-2 file-digest -->
```text
sha256:f8c9add6525717280de3b0d43cf7f3e02eb4d9c8799b55231ef8ac0a05e6b596
```

3. The order of the members in the YAML, the flow style and the spelling `5e-1` do not survive reading and canonicalisation: the input type is written exactly as in the first example. The canonical bytes:

<!-- digest-example-2 canonical -->
```json
{"files":{"types/verdict.schema.json":"sha256:f8c9add6525717280de3b0d43cf7f3e02eb4d9c8799b55231ef8ac0a05e6b596"},"manifest":{"apiVersion":"processgrid/v1alpha1","kind":"Process","metadata":{"name":"check-sample-mass","version":"1.1.0"},"spec":{"input":{"additionalProperties":false,"properties":{"grams":{"minimum":0.5,"type":"number"}},"required":["grams"],"type":"object"},"output":{"$ref":"types/verdict.schema.json"},"start":"decide","steps":{"decide":{"kind":"end","output":{"enough":"${ input.grams >= 2.5 }"}}}}}}
```

4. The digest:

<!-- digest-example-2 digest -->
```text
sha256:758e9e62ef4d16ed8c4e4986b6c8c20f257815a274626fcac9654b64014c615f
```

A change to the schema file, even one that only re-indents it, changes the file digest and therefore the digest of the manifest, although the manifest itself is unchanged.

### A code skill with files

The skill `tare-balance` is written in Python and shipped as two files of its package: its entry module and a module that the entry module imports. The manifest lies in `skills/`, the code in `src/` beside it:

<!-- digest-example-3 manifest -->
```yaml
apiVersion: processgrid/v1alpha1
kind: Skill
metadata:
  name: tare-balance
  version: 1.0.0
spec:
  description: Tares the bench balance before a sample is weighed.
  output:
    type: boolean
  effects:
    - lab-instruments/balance.write
  implementation:
    kind: code
    runtime: python
    function: tare
    source:
      file: ../src/bench/tare.py
      include:
        - file: ../src/bench/units.py
```

The entry module `src/bench/tare.py`:

<!-- digest-example-3 file ../src/bench/tare.py -->
```python
from bench.units import GRAM


def tare(balance):
    return balance.zero(unit=GRAM)
```

The module it imports, `src/bench/units.py`:

<!-- digest-example-3 file ../src/bench/units.py -->
```python
GRAM = "g"
```

Both files enter `files` under the paths written in the manifest, each with the digest of its bytes:

<!-- digest-example-3 canonical -->
```json
{"files":{"../src/bench/tare.py":"sha256:17634ad2860a4a0d35388ffa54e59d97eda9b4c76842452f4b949ad3352e6362","../src/bench/units.py":"sha256:05214af722108c6a9c3db6ee435cdde3182a6c2aa865be86a3b5c6694db8bc43"},"manifest":{"apiVersion":"processgrid/v1alpha1","kind":"Skill","metadata":{"name":"tare-balance","version":"1.0.0"},"spec":{"description":"Tares the bench balance before a sample is weighed.","effects":["lab-instruments/balance.write"],"implementation":{"function":"tare","kind":"code","runtime":"python","source":{"file":"../src/bench/tare.py","include":[{"file":"../src/bench/units.py"}]}},"output":{"type":"boolean"}}}}
```

The digest:

<!-- digest-example-3 digest -->
```text
sha256:993ab581b2a384bec89f7af32fcc5e3b444958713cb5375f6286eb03100f245a
```

Changing the body of `tare`, or the value of `GRAM`, changes a file digest and therefore the digest of the skill, though the manifest is unchanged. Had the code been installed from a wheel instead, `artifact.digest` would be part of the manifest data, and another wheel would give another digest in the same way.

## Immutability

A **registry** is the store of the manifests that have been applied to an engine or its host, with the versions they have and the records of what happened to them. Applying a manifest of a versioned kind adds a version to the registry; once added, a version never changes and is never removed.

- When a manifest is applied whose kind, name and version are those of a version in the registry, and whose digest is the digest of that version, applying it changes nothing and succeeds ([H-LIFE-2](../semantics/host/lifecycle.md#applying-a-version)).
- When its digest differs, the registry rejects it with [`PGV059`](validation.md#pgv059), which points at `/metadata/version` and names both digests ([H-LIFE-3](../semantics/host/lifecycle.md#applying-a-version)). A changed manifest needs a new version.
- A version that is no longer wanted is [retired](#lifecycle), not removed, so that every run and every lockfile that pins its digest can still be explained ([H-LIFE-4](../semantics/host/lifecycle.md#applying-a-version)).

A manifest of a kind that is not versioned replaces the manifest of the same kind and name in the registry when it is applied. The registry keeps a record of each application: who applied it, when, and the digest that was applied.

## Compatibility

When a version is released, it is compared with the version before it, and a change that can break a caller needs a new major version.

**The previous version.** The previous version of a version *V* is the highest version of the same kind and name, by precedence, that is lower than *V*, has no pre-release, and has been released (its state is `released`, `deprecated` or `retired`). A version without a previous version is not compared.

**The interface.** A version is compared with its previous version on:

- its **input type**: a change is breaking unless the input type of the previous version is [assignable](../profiles/assignability.md) to the new one, so that every input a caller could give is still accepted;
- its **output type**: a change is breaking unless the new output type is assignable to the output type of the previous version, so that a caller receives nothing it was not told about;
- its **effects**: a change is breaking when the new version has an effect the previous one did not have, because an environment may deny it or an agent may need an approval for it. Removing an effect is not breaking. The effects of a skill are those it declares; the effects of an agent or a process are those of every skill it can call, directly or through agents and processes, as its lockfile resolves them;
- its **error types**: a change is breaking when the new version can fail with an error type the previous one could not fail with, or when the payload type of an error type both have is not assignable from the new version to the previous one.

The chapter of a kind MAY name further parts of its interface. Where the assignability of two types cannot be decided and is answered as not assignable, the change counts as breaking.

**The rule.** Let *P* be the previous version. When the change from *P* to *V* is breaking, *V* without its pre-release and build metadata MUST NOT satisfy the [range](manifests/common.md#version-ranges) `^P`. A caller that accepts `^P` therefore never receives a breaking change. A version MAY increase its major version without a breaking change.

| *P* | `^P` | A breaking *V* can be |
| --- | --- | --- |
| `1.4.2` | `>=1.4.2 <2.0.0` | `2.0.0`, `2.0.0-rc.1`, `3.1.0`; not `1.5.0` |
| `0.3.1` | `>=0.3.1 <0.4.0` | `0.4.0`, `1.0.0`; not `0.3.2` |
| `0.0.3` | `>=0.0.3 <0.0.4` | `0.0.4` or any later version |

While the major version is 0 the minor version plays the part of the major version: a breaking change increases at least the minor version, as it does for the [specification itself](conventions.md#versioning). Below `0.1.0` every version can break the one before it, which is what `^0.0.3` already expresses.

## Lifecycle

Every version of a versioned kind in a registry is in exactly one of six states. A version enters the registry as `draft` and moves only by the transitions of the table below. How a host carries a transition out, checks its condition and rejects every other transition is defined in [Version lifecycle and promotion](../semantics/host/lifecycle.md#transitions).

| State | Meaning |
| --- | --- |
| `draft` | Applied; the manifest is valid under its schema and nothing more is known. |
| `validated` | The [static gate](manifests/policy.md#the-gates) reported no error: every static rule holds. |
| `verified` | It [satisfies the policy](manifests/policy.md#promotion) of at least one environment. |
| `released` | Its author has released it for use: channels of every environment whose policy it satisfies may point to it. |
| `deprecated` | Still usable, but its author advises against new use. |
| `retired` | No new run may start with it. Runs that have started with it continue to their end. |

| From | To | Condition |
| --- | --- | --- |
| `draft` | `validated` | The static gate passed. |
| `validated` | `verified` | Every gate that the policy of an environment requires passed at its thresholds. The record names the policy and the environment. |
| `verified` | `released` | The version is [compatible](#compatibility) with its previous version, or carries the version number a breaking change needs. |
| `released` | `deprecated` | None. |
| `deprecated` | `released` | None: a deprecation can be withdrawn. |
| `deprecated` | `retired` | No channel of any environment points to the version. |
| `draft`, `validated`, `verified` | `retired` | No channel of any environment points to the version: a version that is abandoned before it is released. |

`retired` is final. A version that fails a gate stays in its state; it can be tried again, and a version that is wrong is replaced by a new version.

What each state allows:

- A [channel](#channels) of an environment MAY be moved only to a version that [satisfies the policy](manifests/policy.md#promotion) of that environment and that is `released` or `deprecated`. In an environment whose policy [allows unreleased versions](manifests/policy.md#the-manifest), it MAY also be moved to a `verified` version, so that a version can be tried before it is released. These conditions are checked when the pointer moves, not while it stands: a pointer whose version no longer satisfies a policy that was tightened after the move stays where it is ([H-GATE-6](../semantics/host/lifecycle.md#promotion)).
- A channel that points to a `deprecated` version is reported as a warning.

**Records.** A host records every transition, with the two states, when, who made it, the gate results it relies on and the reason ([H-LIFE-11](../semantics/host/lifecycle.md#transitions)). The exchange format of these records is not yet part of this specification.

## Channels

A **channel** is a named pointer from a process or an agent to one of its versions, kept by an [environment](manifests/environment.md#channels): `sample-intake` in `prod` may have `stable` at `1.4.0` and `canary` at `1.5.0-rc.2`. The names `stable`, `canary` and `next` are conventional; the specification gives no channel name a meaning of its own.

- A caller targets a channel, never a version: a [trigger](manifests/trigger.md#target) names a process and a channel, and the [baseline](manifests/eval-suite.md#baseline) of an evaluation names a channel.
- When a run starts through a channel, the engine MUST resolve the pointer once, at the start, and MUST pin the version it points to by its digest, together with the digest of every manifest that version refers to, as its lockfile resolves them. The run keeps these pins to its end.
- A pointer moves when the environment is applied with another version for it. Moving it changes the version that later runs start with; a run that has already started keeps its version ([H-LIFE-12](../semantics/host/lifecycle.md#runs-keep-their-versions)). A move is recorded as [H-GATE-4](../semantics/host/lifecycle.md#promotion) says.
- A **rollback** is moving a pointer back to an earlier version. It is an ordinary move, under the same conditions as any other, checked when the rollback is asked for ([H-GATE-5](../semantics/host/lifecycle.md#promotion)): the earlier version is not retired, and its gate results satisfy the policy of the environment.
- Applying the environment with the version a pointer already points to is not a move, and checks nothing about it ([H-GATE-6](../semantics/host/lifecycle.md#promotion)).
- A pointer that is removed makes every later start through it fail. A version that a pointer points to cannot be retired.
- A channel MAY also have a **canary**, a second version that a percentage of the runs started through it start with, chosen by the identifier of each run, and a **shadow**, a version that runs beside every run with its effects suppressed ([Canary and shadow](manifests/environment.md#canary-and-shadow), [Canaries and shadow runs](../semantics/host/rollouts.md)). The canary version and the shadow version move under the same conditions as the version of the channel, except that a canary of more than 0 % and less than 100 % and a shadow need no `drift` gate, whose evidence a version gathers only as a canary ([H-ROLL-1](../semantics/host/rollouts.md#the-canary-and-the-shadow-of-a-channel)).

## Static rules

The static rules of versions are stated once, with their codes, in the catalogue of [static validation](validation.md#versions-packages-and-the-lockfile); the rules that compare a version with others in a registry are checked when a version is applied or changes its state:

- [PGV058](validation.md#pgv058) — Number does not survive canonical JSON.
- [PGV059](validation.md#pgv059) — Applied version has another digest.
- [PGV060](validation.md#pgv060) — Versions differ only in build metadata.
- [PGV061](validation.md#pgv061) — Transition of state is not allowed.
- [PGV062](validation.md#pgv062) — Breaking change within the caret range of the previous version.
- [PGV063](validation.md#pgv063) — Channel points to a version it may not point to.
- [PGV064](validation.md#pgv064) — Channel points to a deprecated version (warning).
