# Shared definitions of manifests

This chapter defines what every manifest kind has in common: how a manifest is read, its envelope and metadata, and the values that several kinds use — names, versions, version ranges, references to other manifests, types, expressions, effects, durations, amounts of money, secret references and file references. Each definition has a schema in [`schemas/common/`](../../schemas/common/README.md); the schemas of the kinds refer to them with `$ref` and do not repeat them.

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

A schema checks the form of a value. Where a rule depends on more than the value itself — on other manifests, on the files of a package, on an environment — the schema cannot check it, and the rule is a **static rule**: an engine checks it before anything runs, and reports a violation as a diagnostic of the area `V` ([Codes](../conventions.md#codes)). Each section says which part of its rules the schema checks. Each static rule is stated once, with its code, in the catalogue of [static validation](../validation.md#the-catalogue), and this chapter links to it.

The examples of this chapter come from one laboratory that receives, weighs and analyses samples.

## Contents

- [Reading a manifest](#reading-a-manifest)
- [The envelope](#the-envelope)
- [Metadata](#metadata)
- [Names](#names)
- [Versions](#versions)
- [Version ranges](#version-ranges)
- [References to manifests](#references-to-manifests)
- [Types](#types)
- [Expressions, templates and plain paths](#expressions-templates-and-plain-paths)
- [Effects](#effects)
- [Durations](#durations)
- [Amounts of money](#amounts-of-money)
- [Secret references](#secret-references)
- [File references](#file-references)
- [The schemas at a glance](#the-schemas-at-a-glance)

## Reading a manifest

A manifest is a YAML document. JSON is a subset of YAML, so a manifest MAY equally be written in JSON.

- An engine MUST read a manifest by the YAML 1.2 core schema. Only `true`, `True`, `TRUE`, `false`, `False` and `FALSE` are booleans and only `null`, `Null`, `NULL`, `~` and the empty scalar are null: `yes`, `no`, `on`, `off` and `y` are strings. A date such as `2026-03-01` is a string. An integer with a leading zero is decimal: `010` is ten.
- A file MUST hold exactly one manifest, as one YAML document.
- The data of a manifest MUST be JSON data. An engine MUST reject a manifest that has a duplicate key in a mapping, a key that is not a string, a tag that is not a tag of the core schema, `.inf`, `-.inf` or `.nan`, or an alias that makes the data recursive. A scalar with an explicit tag of the core schema MUST have the form of that type: `!!int "12"` is an integer, `!!int "twelve"` is an error and not a string.
- A number keeps the exact value it is written with. An engine MUST NOT round it to a binary floating-point number when it validates the manifest: `0.1` is exactly one tenth.

Anchors and aliases MAY be used. The manifest is the data after every alias is replaced by the value it names.

**Quoting expressions.** In YAML, `: ` (a colon followed by a space) inside a plain, unquoted scalar starts a mapping value, ` #` (a space followed by `#`) starts a comment that runs to the end of the line, and inside a flow collection — a `[ … ]` or `{ … }` written in YAML — the characters `{`, `}`, `[`, `]` and `,` are part of the YAML syntax. A string of a manifest written in YAML that holds an [expression](#expressions-templates-and-plain-paths) MUST therefore be quoted when the string contains `: ` or ` #`, or is written inside a flow collection. A conditional `c ? a : b` and a map literal `{'k': v}` contain `: ` and are the usual cases; a string literal such as `'vial #'` contains ` #`. Unquoted, such a string either makes the file impossible to parse ([PGV001](../validation.md#pgv001)) or is read as data other than the string that was meant: `label: ${ 'vial #' + input.vialId }` is read as the string `${ 'vial`, the rest of the line being a comment, and that string is a `${` without its closing `}` ([PGX007](../../profiles/expression-cel.md#embedding-in-manifests)).

```yaml
when: "${ input.urgent ? steps.weigh.output.grams > 0.5 : false }"   # quoted: one string
output: '${ {''vialId'': input.vialId, ''grams'': steps.weigh.output.grams} }'
with: {sampleId: "${ input.sampleId }"}                                  # inside a flow mapping
label: "${ 'vial #' + input.vialId }"                                    # quoted: ' #' is not a comment
```

Double quotes are the simpler choice, because the expression language writes its own strings between single quotes; inside a single-quoted YAML scalar each `'` is written twice. In a JSON manifest every string is quoted already. When a file cannot be parsed and the error falls on a line that holds `${`, the diagnostic suggests quoting the expression ([Quoting an expression](../diagnostics.md#quoting-an-expression)).

A manifest is addressed as the JSON data it stands for. A [diagnostic](../conventions.md#diagnostics) about it points into that data with a JSON pointer, never into the text.

## The envelope

Every manifest has four members, and no other:

```yaml
apiVersion: processgrid/v1alpha1
kind: Skill
metadata:
  name: weigh-sample
  version: 1.2.0
spec: {}
```

| Member | Meaning |
| --- | --- |
| `apiVersion` | The generation of the manifest format. It MUST be `processgrid/v1alpha1`, the only API version. |
| `kind` | The kind of the manifest: one of `Skill`, `Agent`, `Process`, `Trigger`, `Connection`, `Environment`, `Package`, `EvalSuite` and `Policy`. It decides the schema of `spec` and of `metadata`. |
| `metadata` | What identifies and describes the manifest; see [Metadata](#metadata). |
| `spec` | The content of the manifest, defined by the schema of its kind. |

The API version and the version of the specification are independent ([Versioning](../conventions.md#versioning)): the specification is released as `0.1.0` and later versions, and every release of the 0.x series so far defines manifests of the API version `processgrid/v1alpha1`.

**Closed.** Every object of a manifest schema is closed: a member that the schema does not declare makes the manifest invalid. The exceptions are maps whose keys the author chooses, such as `labels`, and they are stated in the description of the map ([Closed objects](../conventions.md#closed-objects)). An engine MUST reject an undeclared member and MUST NOT ignore it.

**How a kind specialises the envelope.** The schema [`envelope.schema.json`](../../schemas/common/envelope.schema.json) is the envelope as a reader sees it before it knows the kind: `kind` is any of the nine kinds and `spec` is an open object. The type profile has no intersection, so a kind does not extend that schema; the schema of a kind is a closed object of its own that refers to the parts of the envelope:

```json
{
  "type": "object",
  "properties": {
    "apiVersion": {"$ref": "common/envelope.schema.json#/$defs/apiVersion"},
    "kind": {"const": "Skill"},
    "metadata": {"$ref": "common/versioned-metadata.schema.json"},
    "spec": {"$ref": "#/$defs/spec"}
  },
  "required": ["apiVersion", "kind", "metadata", "spec"],
  "additionalProperties": false
}
```

A versioned kind refers to `versioned-metadata.schema.json`, any other kind to `metadata.schema.json`. Which kinds are versioned is stated by the schema of each kind.

## Metadata

| Member | Required | Meaning |
| --- | --- | --- |
| `name` | yes | The [name](#names) of the manifest. |
| `version` | in a versioned kind | The [version](#versions) of the manifest. A kind that is not versioned MAY give one; it is then only information. |
| `description` | no | What the manifest is for, for a human reader: a non-empty string of at most 4096 characters. |
| `labels` | no | A map from a label key to a label value, for selecting and grouping manifests. |

`name` and, in a versioned kind, `version` identify a manifest. Among the manifests that are checked together, no two of the same kind may have the same name and the same version, nor two of the same kind that is not versioned the same name: [PGV012](../validation.md#pgv012).

`description` and `labels` have no effect on validation or on execution.

**Labels.**

- A **label key** is a name in kebab-case, `[a-z][a-z0-9]*(-[a-z0-9]+)*`, optionally preceded by a namespace and `/`. A namespace is one or more such names separated by `.`, such as `lab.example`. A key is at most 127 characters long: `shift`, `lab.example/bench`.
- A **label value** is a string of at most 63 characters that is empty or consists of letters, digits, `.`, `_` and `-` and begins and ends with a letter or a digit: `b-12`, `night`, `""`.

A namespace SHOULD be a domain name that the author controls, so that labels of different authors do not collide. Keys without a namespace are for the author of the manifest.

## Names

A name is lower-case letters and digits in groups separated by single hyphens, beginning with a letter, and at most 63 characters long: it matches `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`. `sample-intake` and `centrifuge-2` are names; `Sample-Intake`, `sample--intake`, `2nd-run` and `sample_intake` are not. The schema is [`name.schema.json`](../../schemas/common/name.schema.json).

The same rule is in the [naming conventions](../conventions.md#naming-in-manifests), which also fix how kinds (PascalCase), property names (camelCase) and enumerated values (lower-case kebab-case) are written.

## Versions

A version is a version number of [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html): `1.4.0`, `2.0.0-rc.1`, `0.3.12-beta.2+bench.7`. The schema [`version.schema.json`](../../schemas/common/version.schema.json) checks the whole grammar of SemVer, leading zeros included: `01.4.0` and `1.4.0-01` are rejected, and so are `1.4` and `v1.4.0`. A version is at most 256 characters long.

Versions are ordered by the precedence of SemVer: major, minor and patch compared as numbers, a version with a pre-release lower than the same version without one, and pre-release identifiers compared from left to right, numeric ones as numbers and below alphanumeric ones. Build metadata is ignored by the order: `1.4.0+a` and `1.4.0+b` have the same precedence.

## Version ranges

A version range selects a set of versions, in the style of npm. The schema is [`version-range.schema.json`](../../schemas/common/version-range.schema.json).

### Grammar

```abnf
range       = comparator *( SP comparator )         ; every comparator must hold
comparator  = caret / tilde / operator / exact
caret       = "^" partial
tilde       = "~" partial
operator    = ( ">=" / "<=" / ">" / "<" / "=" ) partial
exact       = number "." number "." number [ pre-release ]
partial     = number [ "." number [ "." number [ pre-release ] ] ]
number      = "0" / ( %x31-39 *DIGIT )              ; no leading zero
pre-release = "-" identifier *( "." identifier )    ; as in SemVer 2.0.0
identifier  = "0" / ( %x31-39 *DIGIT ) / ( *DIGIT ( ALPHA / "-" ) *( ALPHA / DIGIT / "-" ) )
SP          = %x20                                  ; exactly one space
```

A range has no other form. In particular there are no alternatives (`||`), no hyphen ranges (`1.2.0 - 2.0.0`), no wildcards (`1.x`, `*`), no build metadata, no space between an operator and its version, and no bare partial version: `1.2` is rejected, because whether it means exactly `1.2.0` or every `1.2.x` would have to be guessed. An exact version is written in full, `1.4.0`.

### Meaning

A version *v* satisfies a range when it satisfies every comparator and the pre-release rule below allows it. Each comparator is first rewritten into bounds, where a partial version is completed with zeros (`1.2` is `1.2.0`):

| Comparator | Means |
| --- | --- |
| `1.4.0`, `=1.4.0` | exactly that version (build metadata does not take part) |
| `=1`, `=1.2` | `>=1.0.0 <2.0.0`, `>=1.2.0 <1.3.0` |
| `>=P` | *v* ≥ P completed |
| `<P` | *v* < P completed |
| `>1.2.3` | *v* > 1.2.3 |
| `>1`, `>1.2` | `>=2.0.0`, `>=1.3.0` |
| `<=1.2.3` | *v* ≤ 1.2.3 |
| `<=1`, `<=1.2` | `<2.0.0`, `<1.3.0` |
| `~1` | `>=1.0.0 <2.0.0` |
| `~1.2`, `~1.2.3` | `>=1.2.0 <1.3.0`, `>=1.2.3 <1.3.0` |
| `^P` | `>=` P completed, and `<` the version obtained from P by increasing its leftmost component that is not zero, or its last given component when all given components are zero, and setting every component after it to zero |

So `^1.2` is `>=1.2.0 <2.0.0`, `^0.3.1` is `>=0.3.1 <0.4.0`, `^0.0.3` is `>=0.0.3 <0.0.4`, `^0` is `>=0.0.0 <1.0.0` and `^0.0` is `>=0.0.0 <0.1.0`. A pre-release given in P stays in the lower bound: `^2.0.0-rc.1` is `>=2.0.0-rc.1 <3.0.0`.

**Pre-releases.** A version that has a pre-release satisfies a range only if, in addition, at least one comparator of the range, as written, has a version with the same major, minor and patch and a pre-release. `>=2.0.0-rc.1 <2.0.0` admits `2.0.0-rc.2`; `^1.2` admits no pre-release at all, not even `1.3.0-beta.1`. A pre-release is therefore chosen only by a range that names it.

### What the schema checks

The schema checks the grammar above, and that a range is at most 256 characters long. Beyond it:

- A range that admits no version, such as `>=2.0.0 <1.0.0`, is an error: [PGV014](../validation.md#pgv014).
- Where a range is used to select one version among those available, which version is selected is defined with packages and the lockfile.

## References to manifests

A manifest refers to another manifest by its name and a version range, `name@range`: `sample-intake@^1.2`, `centrifuge-run@>=2.1.0 <3`, `assay-report@0.4.1`. The schema [`manifest-reference.schema.json`](../../schemas/common/manifest-reference.schema.json) checks that the reference is a [name](#names), `@` and a [range](#version-ranges), with nothing around `@`; a reference without a range, `sample-intake`, is rejected. Where a kind refers to a manifest without a range, such as a trigger that targets a process through a channel, its schema says so and does not use this definition.

The schema cannot check the length of the name inside the reference, nor what the reference resolves to. Both are static rules: the name is at most 63 characters long ([PGV013](../validation.md#pgv013)), and the reference resolves, among the manifests checked together and those of the packages they depend on, to a manifest of the kind the position requires, with that name and a version that satisfies the range ([PGV015](../validation.md#pgv015)–[PGV017](../validation.md#pgv017)).

## Types

A **type position** is a member of a manifest whose value is a type: the input, the output or the state of a process, the input and output of a skill, the type of a form, the schema of the configuration of a connection type. The schema of each kind says which of its members are type positions; each refers to [`type-reference.schema.json`](../../schemas/common/type-reference.schema.json).

- The value of a type position MUST be a schema of the [type profile](../../profiles/json-schema-profile.md).
- The value of the type position is the **root** of that schema. The rules the profile gives the root of a document apply to it: it MAY have `$schema`, `$id` and `$defs`, and no schema inside it may. A reference `#/$defs/<name>` inside it refers to the `$defs` of that root, never to another part of the manifest.
- A type that is kept in a file of the package is written with the profile's reference form: `{"$ref": "<relative path>.schema.json"}` for the root of the file, or `{"$ref": "<relative path>.schema.json#/$defs/<name>"}` for one of its definitions. The path is resolved against the directory of the manifest, by the same rules as a [file reference](#file-references). The file MUST be a JSON document that is itself a profile schema.

```yaml
input:
  type: object
  properties:
    sampleId:
      type: string
      pattern: "^S-[0-9]{6}$"
    grams:
      type: number
      minimum: 0
  required:
    - sampleId
  additionalProperties: false
output:
  $ref: types/sample.schema.json#/$defs/WeighedSample
```

So that the profile applies to a type wherever it is written, an inline type is delimited by the member that holds it and nothing else: there is no wrapper object and no marker. That is why the reference to a file is not a separate form of value but a schema of the profile's reference kind.

`type-reference.schema.json` validates the value against the [meta-schema of the profile](../../profiles/json-schema-profile.schema.json), which rejects every keyword outside the profile, an object schema without `additionalProperties`, a `$ref` that is not of the allowed forms and a `format` the profile does not recognise. The rules of the profile that its meta-schema cannot express ([the list](../../profiles/json-schema-profile.md#the-rules-the-meta-schema-cannot-express)) are static rules, and so is the resolution of a reference to a file, which exists inside the package and has the definition named: [PGV004](../validation.md#pgv004)–[PGV011](../validation.md#pgv011).

## Expressions, templates and plain paths

A manifest holds expressions in strings. What an expression means, how a template is evaluated and when a string is one or the other is defined by the [expression profile](../../profiles/expression-cel.md#embedding-in-manifests); the schemas only recognise the shape of the string, and treat everything between `${` and `}` as opaque. The schema of each kind says which members may hold an expression.

| Definition | Shape | Pattern |
| --- | --- | --- |
| [Expression](../../schemas/common/expression.schema.json), a whole value | the whole string is `${ … }` with something other than whitespace inside | `^\$\{\s*\S(?:.\|[\n\r\u2028\u2029])*\}$` |
| [Template](../../schemas/common/template.schema.json) | the string contains at least one `${` that does not follow a `$` | `(?:^\|[^$])\$\{` |
| [Plain path](../../schemas/common/plain-path.schema.json) | a whole value that only names a scope and selects fields and literal indexes | `^\$\{\s*IDENT(?:\.IDENT\|\[(?:[0-9]+\|STRING)\])*\s*\}$` |

In the last pattern `IDENT` stands for `[_A-Za-z][_A-Za-z0-9]*` and `STRING` for a quoted string literal of the expression profile, with or without the raw prefix `r`; the schema spells them out. In a table cell `\|` stands for `|`.

Examples:

| String | Expression | Template | Plain path |
| --- | --- | --- | --- |
| `${ input.sample.id }` | yes | yes | yes |
| `${ steps['weigh-sample'].output }` | yes | yes | yes |
| `${ steps.weigh.output.grams > 2.5 }` | yes | yes | no |
| `Sample ${ input.sampleId } is ready` | no | yes | no |
| `Write $${ x } literally` | no | no | no |
| `input.sample.id` | no | no | no |

The shapes overlap on purpose: a whole value contains `${`, so it also has the shape of a template, and a plain path is a whole value. A string such as `${ a } and ${ b }` begins with `${` and ends with `}` and so has the shape of a whole value; the expression profile decides that it is a template. A schema therefore cannot tell every whole value from every template, and does not try: whether a string is one well-formed expression, and every syntax and type error inside it, is decided by the expression profile and reported with the codes of the area `X`.

A member that accepts a template accepts a literal string too: a string without `${` is a template without expressions. The schema of such a member is a string schema, and the template definition is for the places where at least one embedded expression is required.

## Effects

An **effect** is something a skill can do in the world beyond computing its output. Every skill declares its effects; an environment allows or denies effects, and the policy of an agent can require a person's approval before a skill with a given effect runs. Those rules are in the chapters of the kinds; this section defines the names.

An effect is named `<domain>.<action>`, each part beginning with a lower-case letter and made of letters and digits: `network.read`. The schema is [`effect.schema.json`](../../schemas/common/effect.schema.json).

### Core effects

The specification defines these effects. Their definitions are also in the machine-readable vocabulary [`schemas/common/effects.json`](../../schemas/common/effects.json), which has the form of [`effect-declarations.schema.json`](../../schemas/common/effect-declarations.schema.json); where the two differ, this table is right.

| Effect | Definition |
| --- | --- |
| `network.read` | Retrieve data from another system over a network without asking that system to change anything: an HTTP GET, a DNS lookup, reading a feed or a queue without consuming from it. |
| `network.write` | Send data over a network to another system in a way that may change its state: an HTTP POST, PUT, PATCH or DELETE, publishing or consuming a message, calling a remote procedure that is not known to be read-only. |
| `filesystem.read` | Read files or directory listings of a file system that the engine or the host provides, outside the files of the package itself. |
| `filesystem.write` | Create, change, move or delete files or directories of a file system that the engine or the host provides. |
| `database.read` | Query a database or another store of records without changing its content. |
| `database.write` | Insert, update or delete records of a database or another store of records, or change its structure. |
| `message.send` | Send a message that a person receives: an e-mail, a chat message, a text message, a push notification or a letter. |
| `money.move` | Initiate, authorise, capture or reverse a transfer of money or of another monetary value: a payment, a refund, a payout, a transfer between accounts. |
| `code.execute` | Run code or a program that is not part of the skill's own implementation: start a subprocess, evaluate a script or a query language that can run arbitrary code, start a container or a virtual machine. |
| `model.invoke` | Send input to an AI model and receive its output, whether the model runs at a provider or locally. |

- Effects are independent of each other; none implies another. A skill MUST declare every effect whose definition covers something it can do. A skill that sends an e-mail through a remote mail service declares both `message.send` and `network.write`, so that an environment that denies `network.write` also stops it.
- Reading the files of the skill's own package, and computing, are not effects.
- An effect that a skill declares is a core effect or one declared by a package that is available to it: [PGV050](../validation.md#pgv050).

### Effects of packages

A package MAY declare effects of its own, for what the core effects do not name precisely enough, such as starting an instrument:

- The name of an effect a package declares MUST have the form `<package>/<domain>.<action>`, where `<package>` is the name of the package that declares it: `lab-instruments/centrifuge.start`. The schema checks the form; that `<package>` is the name of the declaring package is a static rule: [PGV071](../validation.md#pgv071).
- A package MUST declare its effects in its `Package` manifest, as a map in the form of [`effect-declarations.schema.json`](../../schemas/common/effect-declarations.schema.json): each name with a `description` that defines it as precisely as a core effect is defined. Where in the `Package` manifest the map lies is defined by the schema of that kind.
- A package MUST NOT declare a name without a namespace: those names belong to the core effects, so a package can neither redefine a core effect nor add one. A package MUST NOT declare an effect in the namespace of another package.
- An effect of a package is used by its full name. A skill of any package that depends on the declaring package MAY declare it.
- An effect of a package does not replace a core effect: a skill that starts a centrifuge over the network declares `lab-instruments/centrifuge.start` and `network.write`.

## Durations

A duration is a length of time written as one or more components, each a non-negative integer without leading zeros followed by a unit, with nothing between them. The schema is [`duration.schema.json`](../../schemas/common/duration.schema.json).

```abnf
duration = 1*component                                ; units in the order below, each at most once
component = number unit
unit     = "d" / "h" / "m" / "s" / "ms"
number   = "0" / ( %x31-39 *DIGIT )
```

| Unit | Length |
| --- | --- |
| `d` | 86 400 seconds |
| `h` | 3 600 seconds |
| `m` | 60 seconds |
| `s` | 1 second |
| `ms` | 0.001 seconds |

- The units MUST appear in the order of the table, and each at most once: `1h30m`, `1d12h`, `2m500ms` and `1d2h3m4s5ms` are durations; `30m1h` and `1h2h` are not.
- The value of a duration is the sum of its components. A component is not limited by the next larger unit: `90m` is a duration and equals `1h30m`.
- A day is exactly 24 hours. A duration does not depend on a calendar, a time zone or daylight saving time. There are no weeks, months or years, because the length of a month or a year depends on the date it is counted from: a period of the calendar is not a duration.
- There are no fractions, no signs and no spaces: `1.5h`, `-5m` and `30 s` are rejected. ISO 8601 durations such as `PT30S` are rejected too.
- `0s` is a duration. Where a duration of zero makes no sense, such as a timeout, the schema of the kind says so.

A duration is at most 64 characters long. An engine MUST compute with the exact value of a duration, in milliseconds.

## Amounts of money

An amount of money is an object with two members, and no other ([schema](../../schemas/common/money.schema.json)):

```yaml
cost:
  amount: 250
  currency: EUR
```

- `currency` is the alphabetic code of a currency in ISO 4217, three upper-case letters: `EUR`, `USD`, `JPY`.
- `amount` is an integer number of the minor units of that currency, as ISO 4217 defines them: 250 with `EUR` is 2.50 euros, and 250 with `JPY`, which has no minor unit, is 250 yen. An amount is never a fraction, so that no amount depends on how a binary floating-point number rounds.
- An amount is non-negative: every amount the kinds use so far is a limit or a price.

That the code is one that ISO 4217 assigns is not checked by the schema; where it matters, the chapter of the kind says so.

## Secret references

A secret — a password, a token, a key — is never written in a manifest. A manifest names it, and an environment supplies its value from its secret store when it is needed. The schema is [`secret-reference.schema.json`](../../schemas/common/secret-reference.schema.json).

```yaml
password:
  secret: lab-database/password
```

- A secret reference is an object with the single member `secret`, the name of the secret: kebab-case names separated by `/`, at most 253 characters.
- Every member of a manifest that holds a secret MUST be a secret reference. Because a secret reference is an object, a string written where a secret is expected — `password: S3cr3t!` — is rejected by the schema, and so is an object with any other member.
- The name of a secret is not secret. Whether the secret exists in the store of an environment is a static rule, checked against that environment: [PGV041](../validation.md#pgv041).
- An engine MUST NOT write the value of a secret into a diagnostic, a log, the history of a run or anything else it records.

## File references

A manifest refers to a file of its package — instructions, a prompt, a document — with a file reference. The schema is [`file-reference.schema.json`](../../schemas/common/file-reference.schema.json).

```yaml
instructions:
  file: prompts/classify-sample.md
```

- A file reference is an object with the single member `file`, a relative path with `/` as separator, at most 1024 characters long. It is resolved against the directory that holds the manifest.
- A segment of the path consists of letters, digits, `.`, `_` and `-` and begins with a letter, a digit or `_`. The path MUST NOT be absolute, MUST NOT have an empty segment, a trailing `/` or a backslash, and MUST NOT have a `.` segment or a `..` segment, except `../` segments at its start, which climb out of the directory of the manifest. A URL is not a path.

The schema checks these rules of form. Beyond it, the resolved path lies inside the package, through no `..` segment and no symbolic link that leaves it ([PGV018](../validation.md#pgv018)), and the file exists and is a regular file ([PGV019](../validation.md#pgv019)). What the content of the file must be is defined by the member that refers to it.

## The schemas at a glance

The schemas of the kinds refer to these definitions by the relative paths below, written from `schemas/` (for example `common/name.schema.json`). Each schema has valid and invalid examples in [`examples/`](../../examples/README.md) under the directory named in the first column.

| Name | Schema | What the schema checks |
| --- | --- | --- |
| `envelope` | [`envelope.schema.json`](../../schemas/common/envelope.schema.json), with `$defs` `apiVersion` and `kind` | the four members; `spec` is open |
| `metadata` | [`metadata.schema.json`](../../schemas/common/metadata.schema.json), with `$defs` `description`, `labels` and `labelValue` | metadata of a kind that has no version |
| `versioned-metadata` | [`versioned-metadata.schema.json`](../../schemas/common/versioned-metadata.schema.json) | metadata with a required `version` |
| `name` | [`name.schema.json`](../../schemas/common/name.schema.json) | the form and length of a name |
| `version` | [`version.schema.json`](../../schemas/common/version.schema.json) | Semantic Versioning 2.0.0 |
| `version-range` | [`version-range.schema.json`](../../schemas/common/version-range.schema.json) | the grammar of a range |
| `manifest-reference` | [`manifest-reference.schema.json`](../../schemas/common/manifest-reference.schema.json) | `name@range` |
| `type-reference` | [`type-reference.schema.json`](../../schemas/common/type-reference.schema.json) | the meta-schema of the type profile |
| `expression` | [`expression.schema.json`](../../schemas/common/expression.schema.json) | the shape of a whole value |
| `template` | [`template.schema.json`](../../schemas/common/template.schema.json) | at least one embedded expression |
| `plain-path` | [`plain-path.schema.json`](../../schemas/common/plain-path.schema.json) | the shape of a plain path |
| `effect` | [`effect.schema.json`](../../schemas/common/effect.schema.json) | the form of an effect name |
| `effect-declarations` | [`effect-declarations.schema.json`](../../schemas/common/effect-declarations.schema.json) | a map of effect names to definitions |
| `duration` | [`duration.schema.json`](../../schemas/common/duration.schema.json) | the grammar of a duration |
| `money` | [`money.schema.json`](../../schemas/common/money.schema.json) | an integer amount of minor units and a currency code |
| `secret-reference` | [`secret-reference.schema.json`](../../schemas/common/secret-reference.schema.json) | an object that names a secret |
| `file-reference` | [`file-reference.schema.json`](../../schemas/common/file-reference.schema.json) | the form of a relative path |

Every rule that this chapter calls a static rule is beyond these schemas.
