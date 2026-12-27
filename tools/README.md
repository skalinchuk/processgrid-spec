# pgspec — validation tooling

`pgspec` checks the content of this repository: schemas, examples, conformance cases
and the formatting of JSON and YAML files. It needs Python 3.12+ and
[uv](https://docs.astral.sh/uv/).

```sh
uv sync --project tools --locked        # once
uv run --project tools pgspec check     # everything
uv run --project tools pgspec fmt       # rewrite files into canonical form
uv run --project tools pgspec fmt --check
uv run --project tools pgspec pins      # set the pins of the decide cases from their manifests
uv run --project tools pgspec pins --check
uv run --project tools python -m pgspec check --results results.json
uv run --project tools pgspec validate FILE...  # documents against the schemas
uv run --project tools pgspec api       # the control-API contract and the http cases
uv run --project tools pgspec evals     # the eval cases
```

`--root DIR` selects the repository to check. By default it is the checkout this package
lives in, or, for an installed copy, the top level of the git work tree of the current
directory.

The files looked at are the tracked files plus untracked files that git does not ignore,
so a new file is checked before it is added.

## Output

One line per finding, then one summary line:

```text
path[:line|#/json/pointer]: CODE message
pgspec check: 0 findings; 0 schemas, 0 valid examples, 0 invalid examples, 0 cases, 0 events of decide histories, 0 events of eval histories, 0 formatted files, 0 package files, 0 library files
```

A location is a path relative to the repository root, refined by a 1-based line
(`path:line`) or by a JSON pointer into the parsed document (`path#/pointer`; `path#` is
the document root). Exit status: `0` no findings, `1` findings, `2` usage error, `3`
internal error.

No input makes the program end in a traceback. An error that no check handles is a defect
of the checker and is reported as the single finding `PGT003`, with exit status `3`: the
run is incomplete, so neither the findings printed before it nor their absence mean
anything, and no results file is written. A file nested more deeply than the checker
can follow is not such an error: it is reported as a file that cannot be parsed
(`PGD002`, `PGD003`).

`pgspec check --results FILE` also writes a JSON array with one record per example and
case:

```json
{
  "kind": "invalid-example",
  "path": "examples/invalid/process/missing-name.yaml",
  "schema": "schemas/process.schema.json",
  "expected": [{"code": "PGS001", "pointer": "/metadata"}],
  "actual": [{"code": "PGS001", "pointer": "/metadata", "message": "'name' is a required property"}],
  "findings": [],
  "verdict": "pass"
}
```

`kind` is `valid-example`, `invalid-example`, `case` or `package-file`; `findings` lists
the codes of the findings about that file. `verdict` is one of:

- `pass`: the file was compared with its schema and, for an invalid example, with its
  sidecar, and there is no finding about it;
- `fail`: it was compared and there are findings;
- `unevaluated`: the comparison did not take place, and the member `reason`, present only
  with this verdict, says why: the diagnostics table could not be loaded, the example
  directory is not in the index, the schema is not valid, the file cannot be read, or an
  invalid example has no usable sidecar. Findings may stand beside it, but an
  `unevaluated` record is never a pass.

A record says `pass` only for something that was checked. The exit status is that of the
findings; a run with an `unevaluated` record always has at least one.

## Validating documents

`pgspec validate` validates documents that need not be files of the repository — the
manifests of a package, a lockfile, a conformance case — against the schemas of the
repository, and is the one interface for doing so from outside: a caller gives files and
reads a report, and needs nothing else of the tool.

```sh
uv run --project tools pgspec validate FILE...                     # each by its kind
uv run --project tools pgspec validate --kind Process FILE...      # as manifests of a kind
uv run --project tools pgspec validate --schema PATH FILE...       # against one schema file
uv run --project tools pgspec validate --format text FILE...       # one line per diagnostic
```

Each `FILE`, JSON or YAML by its suffix (`.yaml`, `.yml` are YAML), is read as JSON data
the way the checker reads the files of the repository: numbers keep their exact value, a
duplicate key, a tag beyond the core schema or a second document is an error. It is then
validated against one schema: by default that of the manifest kind its `kind` names, or
the envelope, `schemas/common/envelope.schema.json`, when it is not an object or names no
kind; with `--kind KIND`, that of the kind `KIND` (`Process`, `EvalSuite`, …); with
`--schema PATH`, the schema file at `PATH`, a path in the repository such as
`schemas/lockfile.schema.json`. Only schema validity is checked, with the codes of
the area `S` at the locations that
[Diagnostics of a schema violation](../docs/diagnostics.md#diagnostics-of-a-schema-violation)
fixes; the static rules beyond it ([`docs/validation.md`](../docs/validation.md)) are an engine's.

The report, printed to standard output, is one JSON document:

```json
{
  "formatVersion": 1,
  "valid": false,
  "files": [
    {
      "path": "process.yaml",
      "schema": "schemas/process.schema.json",
      "valid": false,
      "diagnostics": [
        {"code": "PGS001", "severity": "error", "message": "'name' is a required property", "pointer": "/metadata"}
      ]
    }
  ]
}
```

`files` holds one entry per `FILE`, in the order given, with `path` as given. Each
diagnostic has the members of the [diagnostic format](../docs/conventions.md#diagnostics)
that schema validation fills: `code`, `severity`, always `error`, `message`, whose wording
is not stable, and `pointer`, a JSON pointer into the document. A file that cannot be read
as JSON data has `schema: null` and one diagnostic with the [finding
code](#finding-codes) of the problem — `PGD001` unreadable or missing, `PGD002` and
`PGD003` invalid JSON or YAML, `PGD004` a duplicate key, `PGD005` not JSON data — with the
1-based `line` when it is known. `formatVersion` changes when the report changes in a
way a reader must know of.

Exit status: `0` every file is valid; `1` at least one file has a diagnostic; `2` a usage
error, such as no `FILE`, both `--kind` and `--schema`, a kind that does not exist or a
schema file the repository does not hold, with the reason on standard error and no
report; `3` an internal error, reported as `PGT003`.

## What is checked

### Schemas

Every `*.schema.json` under `schemas/`, `profiles/`, `conformance/` and `benchmarks/` must

- be valid under the JSON Schema 2020-12 meta-schema;
- use, in `pattern` and as the keys of `patternProperties`, only regular expressions the
  validator can match with. The validator uses the `re` module of Python, so an
  expression that module does not compile is reported (`PGM001`, at the keyword or key)
  even if another dialect of regular expressions accepts it;
- declare `$schema` as `https://json-schema.org/draft/2020-12/schema`;
- declare `$id` as the base URI followed by the file's path in the repository, for
  example `https://processgrid.ai/spec/schemas/common/diagnostic.schema.json`. The base is
  the single constant `SPEC_BASE_URI` in `src/pgspec/config.py`;
- have a non-empty `title` and `description`;
- use `$ref` only to schemas of this repository, itself included; see
  [References](#references);
- use `format` only with values the checker asserts: `date`, `email`, `idn-email`,
  `ipv4`, `ipv6`, `regex`, `uuid`. Other values would be ignored silently by the
  validator, so they are reported instead;
- under `schemas/`, `conformance/` and `benchmarks/`, be a schema of the type profile; see
  [The type profile](#the-type-profile).

A schema with a `PGM001` finding is not used for validation, and neither is a schema that
refers to it, directly or through other schemas; each such reference is a `PGM006`
finding. Their examples are not checked: the index entry is reported (`PGE002`) and the
records of the examples say `unevaluated`.

Nothing is fetched. The 2020-12 meta-schemas come from the locked dependency
`jsonschema-specifications`, which bundles them as package data, and references between
repository schemas are resolved from a registry of the schema files keyed by `$id`.
A reference to anything else is a finding, never a download.

#### The type profile

Every schema under `schemas/`, every `conformance/*.schema.json` and every
`benchmarks/**/*.schema.json` must be a *profile
schema*: inside the subset of JSON Schema that
[`profiles/json-schema-profile.md`](../profiles/json-schema-profile.md) defines. The
schemas under `profiles/` are not bound: the meta-schema of the profile describes schemas,
and is not one of them.

Membership is decided by two parts together, as the profile says:

- the meta-schema of the profile, `profiles/json-schema-profile.schema.json`, which the
  checker loads from the repository it checks, like any other schema;
- the rules that no JSON Schema can express, which the checker applies by code: every
  pattern parses under the grammar of the portable subset; a union has branches of
  pairwise disjoint types, and its object branches share a discriminator fixed by
  distinct `const` values (references, to other files too, are followed); every
  reference resolves to a schema; every cycle of references through definitions passes
  through `properties`, `items`, `prefixItems` or the values of a map; every name in
  `required` is declared; `const` and `enum` values have the declared type, and `const`
  beside `enum` is one of its values; `items: false` stands only beside `prefixItems`;
  and the bounds of a schema admit a value.

Beside the code rules, the checker walks the schema and explains keyword by keyword what
the meta-schema rejects — a keyword outside the profile, one that does not apply to the
declared type, an object without `additionalProperties`, a `format` the profile does not
recognise — because the meta-schema's own verdict says only that no kind of schema
matched. Where the walk finds nothing and the meta-schema still rejects the schema, the
failures of the meta-schema are reported as they are, so the meta-schema stays binding.

Each violation is a finding `PGM008` at the offending keyword or schema, and its message
names the rule in brackets, for example
`schemas/common/x.schema.json#/$defs/a/allOf: PGM008 outside the type profile [keyword]:
intersections (allOf) are not in the profile`. The rule names are the keys of `RULES` in
`src/pgspec/profile.py`.

A repository without `profiles/json-schema-profile.schema.json` has no type profile, and
then no schema is checked against it. A meta-schema that is not itself a valid schema has
its own findings (`PGM001`); the code rules are still applied.

#### Regular expressions

When the checker validates an example or a case, `pattern` and the keys of
`patternProperties` have the meaning the type profile gives them, not the meaning of
Python's `re` module: the pattern is a search, unanchored; `$` matches only at the end of
the input; `.` matches every code point except U+000A, U+000D, U+2028 and U+2029; `\d`,
`\w` and `\s` are the ASCII classes `[0-9]`, `[A-Za-z0-9_]` and `[\t\n\v\f\r ]`.
The checker translates each pattern of the portable subset into an equivalent pattern of
`re` (`src/pgspec/patterns.py`) before it validates. An expression outside the subset can
stand only in a schema that the profile does not bind, or in one that already has a
`PGM008` finding; it is matched with the meaning `re` gives it.

#### References

A `$ref` is resolved the way the validator resolves it, and must end at a schema:

- The reference is a URI reference. It is resolved against the identifier of the schema
  resource it is written in: the `$id` of the file, or the `$id` of an *embedded
  resource*, a subschema below the root that declares its own `$id`. Inside an embedded
  resource `#/$defs/t` therefore means the `$defs` of that resource, not of the file.
- The target is a schema file of this repository or an embedded resource of one,
  optionally narrowed by a fragment: a JSON pointer (`#/$defs/name`) or the name of an
  `$anchor` (`#name`).
- A JSON pointer must lead to a *schema location*: every step goes through a keyword
  that holds schemas (`$defs`, `properties`, `patternProperties`, `dependentSchemas`,
  `items`, `prefixItems`, `allOf`, `anyOf`, `oneOf`, `not`, `if`, `then`, `else`,
  `contains`, `propertyNames`, `additionalProperties`, `unevaluatedProperties`,
  `unevaluatedItems`, `contentSchema`), and the target is an object or a boolean. A
  pointer to anything else — `#/title`, a value inside `const`, `enum`, `default` or
  `examples`, the `properties` map itself, a location under `definitions` — is a finding
  even though something is there.
- An embedded `$id` must be unique in the repository: one that resolves to the
  identifier of a schema file or of another embedded resource is a finding (`PGM003`).
  A file with an `$id`, at the root or embedded, that is not a URI reference is a finding
  (`PGM003`) and takes no further part in the check: no reference reaches it.
- `$dynamicRef` and `$dynamicAnchor` are not supported and are findings wherever they
  appear; `$anchor` and `$ref` express the same for a repository whose schemas are all
  known.

All of these are reported as `PGM006` at the keyword, unless said otherwise.

### Normalisation pairs

[`profiles/normalisation-pairs.yaml`](../profiles/normalisation-pairs.yaml) holds the test pairs of the [normalisation of derived schemas](../profiles/normalisation.md#test-pairs): an emitted schema with the profile schema that normalisation gives and the rules that give it, or with a rejection and its code. The check (`src/pgspec/normalisation.py`) reads the rules and rejections from the anchors `p-norm-<n>` and `p-reject-<n>` of `profiles/normalisation.md`, and reports

- a `normalised` schema that is not a profile schema: invalid under the meta-schema of the profile, or breaking a rule the meta-schema cannot express (`PGM009`);
- a `code` that is not in [`schemas/common/diagnostic-codes.json`](../schemas/common/diagnostic-codes.json) (`PGM010`);
- a missing or empty file of pairs, a file without pairs, a pair without the members of its form or with an `id` already used, and a missing chapter, registry or meta-schema (`PGM011`);
- a rule or rejection that no pair cites, a pair that cites one the chapter does not number, and a rejection whose emitted schema is a profile schema, which would need no rejection (`PGM012`).

A tree that holds neither the chapter nor the file of pairs, such as a test repository built for another check, is not checked; once either is present, all four files are required. The summary line of `pgspec check` ends with the number of pairs, of rejections among them and of rules cited. Whether a normalised schema accepts exactly the instances of the emitted one is the claim of the rules, which the tests of the schema-profile spike sample; the check does not decide it.

### Examples

`schemas/index.json` maps an example directory name to a schema:

```json
{
  "process": "schemas/process.schema.json"
}
```

A missing index is an empty index. Then

- every `.yaml`, `.yml` and `.json` file under `examples/valid/<name>/` must validate
  against the schema of `<name>`;
- every such file under `examples/invalid/<name>/` must fail, and must fail *as
  declared* in the sidecar next to it, `<file>.expected.json`:

  ```json
  [
    {
      "code": "PGS001",
      "pointer": "/metadata"
    }
  ]
  ```

  The sidecar lists at least one diagnostic. The diagnostics the example actually
  produces are compared with the list as a set of (code, pointer) pairs: a listed pair
  that is not produced and a produced pair that is not listed are both findings.

Other files in the example directories (a `README.md`, say) are ignored.

### Conformance cases

Every `.yaml`, `.yml` and `.json` file under `conformance/` is a case, except
`*.schema.json` files and anything inside a `results/` directory. A case must validate
against `conformance/case.schema.json`.

Beyond the schema, the checker enforces the rules of the case format that a schema cannot
express:

- the `id` of a case is unique among all cases of the repository, self-tests included;
  each case that shares its `id` is a finding that names the others (`PGC002`);
- a case of the suite, that is a case under `conformance/cases/`, lies at
  `cases/<type>/<id>.yaml`: the directory is its `type`, the file its `id`, the suffix
  `.yaml` (`PGC003`). Cases elsewhere under `conformance/`, such as the self-tests, may
  lie anywhere;
- in a validation case, the `source` of an expected diagnostic is the name of one of the
  given manifests or files, and is present when the case gives more than one of them
  together (`PGC004`);
- a case that gives `manifests` gives at least one: the map is not empty (`PGC005`). The
  type profile has no keyword that bounds the size of a map, so the case schema cannot
  say it.

These rules are checked on every case that can be read, whether or not it can be
validated against the case schema.

A validation case of the suite that is valid against the case schema and is
*schema-level* is executed. A case is schema-level when it gives only manifests, every
rule it cites in `rules` is a code of the area `S`, and every one of its manifests violates
its schema: such a manifest takes part in no other rule ([How the rules are
applied](../docs/validation.md#how-the-rules-are-applied)), so schema validation alone
decides the case. The choice never depends on what the case expects: a case with a
manifest that is valid under its schema depends on the static rules, which the checker
does not implement, and is skipped whether it expects `valid` or a diagnostic. An executed
case is run as follows: each manifest is validated against the schema of its `kind`
(`schemas/<kind>.schema.json`), or against `schemas/common/envelope.schema.json` when it
is not an object or names no kind, and the diagnostics are compared with the expectation
by the rules of the case format, `source` and severity included. Every difference is a
finding `PGC006` at `/expect`. The code is in `src/pgspec/conformance.py`.

A decide case of the suite whose history begins with `run.started` is replayable only when
its pins are the digests of the manifests it gives ([conformance/README.md](../conformance/README.md#decide)).
The checker computes them from the manifests and their files by the digest rule of
[docs/versioning.md](../docs/versioning.md#the-digest-rule), without deciding any command,
and reports:

- `given.packages` that does not put every manifest into exactly one package, or that
  names a manifest the case does not give (`PGC007`);
- a process or a resolution of `run.started` that is not what the manifests give: a digest,
  version or package that differs, a resolution the run does not reach, one it reaches
  that is missing, and a manifest without a digest (`PGC008`);
- a pin that an event or an expected command carries, as `uses`, `skill` or `process`,
  that is not the pin of the reference of its step — or, for a call of an agent, of the
  agent's reference with that name — nor otherwise a pin of the run (`PGC009`).

Every event of the history of a decide case of the suite, and of a decide scenario of the [independent expectations](../conformance/README.md#independent-expectations-for-evaluation-rollouts-and-drift), is an event of a run: it validates against [`schemas/semantics/event.schema.json`](../schemas/semantics/event.schema.json), against the definition of its type when it names one (`PGC021`). So is every event of a history that an eval case gives in `given.histories` — an eval case of the suite, an eval self-test under `conformance/selftest/eval/` and an eval scenario of the independent expectations — from which a host derives an observation ([H-EVAL-2](../semantics/host/evaluation.md#running-a-suite)); the finding points at the event, `/given/histories/<record>/<index>`. The case schema leaves an event open, so that a format self-test can give fictional events; those under `conformance/selftest/decide/` are not checked. The summary line counts the events checked, of decide histories and of eval histories apart, and a suite with decide cases but no event of a decide history checked, or with eval cases but no event of an eval history checked, is a finding. The code is in `src/pgspec/histories.py`.

`pgspec pins` rewrites every decide case whose pins differ so that they are what the
manifests give, keeping the version an existing resolution chose when it is still a
satisfying manifest of the case; `pgspec pins --check` changes nothing and fails when a
case would change. A case whose data does not change keeps its text. The code is in
`src/pgspec/pins.py`.

Every validation case, of the suite and the self-tests, whose manifest is valid under its
schema and holds a number that does not survive the round trip of canonical JSON
(`docs/versioning.md`, Canonical JSON) expects `PGV058` at that number, unless it allows
additional diagnostics: every engine reports it. A number it omits is a finding `PGC010`
at `/expect`. The generated assignability cases are held to the same rule.

The cases are found before anything else is looked at, so a case never drops out of the
check: when the case schema is missing or not valid, every case is a finding (`PGC001`),
is counted in the summary and has the verdict `unevaluated`. A tree without any case
needs no case schema.

### The control API

`pgspec api` checks the control-API contract, `api/control-api.openapi.yaml` ([api/README.md](../api/README.md)), and the http cases of the suite against it. The code is in `src/pgspec/api.py` and `src/pgspec/http_cases.py`. About the contract it reports:

- a contract that is missing, cannot be read, is not an object or has no operation (`PGO001`);
- a contract that is not OpenAPI 3.1.1: `openapi` is not `3.1.1`, or the structural validation of [`openapi-spec-validator`](https://github.com/python-openapi/openapi-spec-validator), pinned in `uv.lock`, fails (`PGO002`). The library reads the files the contract refers to from this repository and from nowhere else;
- a `$ref` or `$dynamicRef` of the contract that does not resolve to a place inside the specification: an external URL, a file that is not in the repository, or a fragment that names nothing (`PGO003`). It is checked before the structural validation, which then does not run;
- an operation without an `operationId`, or with one that another operation has (`PGO004`);
- an operation without a success response, `2xx` (`PGO005`), or without an error response, `4xx` or `5xx` (`PGO006`);
- an error response whose JSON body is not `#/components/schemas/Errors` (`PGO007`);
- an operation other than `GET` that does not take `#/components/parameters/IdempotencyKey`, or one whose `200` body is a `…Page` schema and does not take the parameters `Cursor` and `Limit` (`PGO008`);
- a component schema, a property of any schema of the contract or a parameter without a description; a property that is a `$ref` takes the description of what it refers to (`PGO009`);
- an object schema that does not state `additionalProperties`, among the component schemas and the schemas written inline in a parameter, a header, a request body or a response, wherever they are (`PGO010`);
- a part of OpenAPI or JSON Schema that the lint does not follow: operations under `webhooks` or under the `callbacks` of an operation, a path item whose `$ref` leads outside the contract or that has members other than `summary` and `description` beside its `$ref`, and `$id`, which would change the base that the relative references of a schema resolve against (`PGO011`). These are checked before the structural validation, which then does not run. A path item whose `$ref` leads inside the contract is followed: its operations are linted where they are written.

About each http case under `conformance/cases/http/` it reports:

- a request whose method and path are no operation of the contract (`PGC011`). The path is relative to the base URL of the host: a path with a scheme or an authority, such as `//other/runs`, or with an empty segment, such as `/runs/`, is no operation;
- a request whose parameters or body do not validate against its operation, or whose operation requires a parameter of the path or the query, or a body, that it does not have — or, for a request marked `outsideContract`, one that validates at the part the mark names, or fails the contract at any other part; a request that names an `earlierFailure` and is not marked, that names `authentication` and is authenticated or addresses an operation outside the authentication hook, or `signature` and addresses an operation behind it; and a marked request without `as` to an operation behind the hook that names no `earlierFailure`; a `runId` on a request that is not to `startRun`, that names a run of `given.runs` or of an earlier request, or, on a request expecting `201`, that follows a request to `applyManifests`, `applyPackage`, `moveChannel` or `rollBackChannel` (`PGC012`);
- an expected response whose status the operation does not declare; a response to a request marked `outsideContract` whose status is not the rejection the [case format](../conformance/README.md#http) gives for it, `422` for the body, `400` for a parameter of the path or the query, `401` for an earlier failure and 4xx for a header field; an expected body compared by `equal` that does not validate against the declared body; a body compared by `diagnostics` for a response that is not an error body, or whose diagnostics do not form one; a body compared by `schema`, or the data of an event of a `stream` compared so, whose schema is not JSON Schema 2020-12, has a reference at a place it reads as a schema that does not resolve to a schema inside it, whether or not validating the example reaches the reference, or has no `example` that validates against it and against the declared body; a `content-type` that the response does not declare, and a body matcher on a response whose declared or expected media type is not JSON; a `stream` in a response that does not name `content-type: text/event-stream`, with no event, with an event that is no type of the history or whose data is compared by `diagnostics`, whose `equal` value or `schema` example does not validate against the schema of an event of its type, or whose last event is not a final event of the run; an error response that expects no diagnostic of severity `error`, or a diagnostic, in any matcher, whose code is not in the registry, whose severity is not the one the registry gives, whose `source` names no manifest of the request body, or, for a code of the area `A`, that has a `source` or another status or pointer than its catalogue gives; a `201` to a request with `runId` through a channel the given environment does not have, whose `equal` value or `schema` example shows another `process.version` than the one the identifier is assigned to ([H-ROLL-4](../semantics/host/rollouts.md#assignment), computed by `src/pgspec/rollouts.py`), or another `runId` than the request fixes, or another `process` than the complete pin of that version in the registry, or whose `schema` matcher also accepts the example with the other version of the channel, with the pin of another version of the process in the registry or with another `runId`, or does not require `runId` by `const` or by an `enum` of that one identifier; a `201` to a request to `startRun` without `runId`, before any request that can move a channel, through a channel whose canary takes more than 0 % and less than 100 % of the runs, whose `equal` value shows a `process.version`, or whose `schema` matcher rejects the example with the complete pin of the other version of the channel in the registry; and a number of expected responses other than the number of requests (`PGC013`);
- a secret in `given.environments`, listed in `secrets` or given a value in `secretValues`, for an environment whose `Environment` manifest has no `secretStore`, which supplies no secret (`PGC014`). A name outside the `prefix` of the store is not a finding: a store that several environments share holds the secrets of each.
- a gate result in `given.registry.gateResults` whose `digest` is the digest of no version of `given.registry.versions`, which no policy could ever count ([H-GATE-1](../semantics/host/lifecycle.md#gate-results)) (`PGC015`).

The suite without an http case is a finding (`PGO001`), and so are a case that sends no request — a file that is not an object, or whose `given.requests` is missing or empty, even when it can be read — and a suite whose cases send no request in all (`PGO001`). The sequences under `conformance/selftest/http/independent/`, the [independent expectations](../conformance/README.md#independent-expectations-for-the-http-cases) for the http cases, and the http scenarios under `conformance/selftest/eval/independent/`, whose names begin with `http-`, are checked as the http cases are, with the same findings, and none of them, or none that sends a request, is a finding (`PGO001`). The other self-tests and the examples of the case format are synthetic and are not checked against the contract.

Its summary line counts what it checked: `pgspec api: 0 findings; 23 operations, 12 codes of the control API with a status, 216 requests of 136 http cases, 7 of them with the identifier of their run fixed, 129 requests of 59 independent sequences`. `scripts/verify.sh spec` runs it after `pgspec check` and fails when it reports a finding or counts no operation.

`pgspec generate` lists, in `conformance/COVERAGE.md`, the http cases that send a request to each operation of the contract, with how many of them expect a success (`2xx`) and a failure (`4xx` or `5xx`) in response to it, and fails when an operation has no case that succeeds or none that fails.

### Eval cases

`pgspec evals` checks every eval case of the suite, under `conformance/cases/eval/` ([the case format](../conformance/README.md#eval)). The code is in `src/pgspec/eval_cases.py`. The schema of a case cannot relate the members of `given` to each other or the expectation to them; this command does, and reports:

- a case whose given does not hold together: `suite` or `environment` names no manifest of its kind, or more than one; `target` is no version of the suite's target among the manifests, or does not satisfy its range; a reference of the candidate, or of a process or an agent that one leads to — the `uses` of a `skill`, `agent` or `subprocess` step at any depth, an item of the `skills` of an agent — that resolves to no manifest of the case of a kind its place takes ([PGV015](../docs/validation.md#pgv015), [PGV016](../docs/validation.md#pgv016)); an identifier in the `path` of an observation of a process — of a record, of a live run of a timeline or of a record of a scheduled re-evaluation — that is no step of the candidate; the skill of a metric resolves to no skill of the case; the output type of the skill of a metric is not a JSON Schema or has a reference that does not resolve among the `files` of the case, relative to the name of the skill, or that leads to a file that is not a JSON Schema as a whole or to a place in it that is not a schema; a model-judged metric whose skill is not a prompt skill, or a suite with one and no `judge`; the `input` of a record that does not have the input type of the candidate (for an agent without `input`, the closed empty object), or an `expected` of a record or the output of a completed run that does not have its output type, or a type of the candidate that cannot be used; a judge connection of the suite that the environment does not bind to a connection of the type `model-provider` of the case; a manifest is not valid under the schema of its kind; the records of the dataset do not have unique identifiers; `interrupted` names a record the dataset does not have; there is not an observation for every record whose run completed or failed and for no other; there is not exactly one answer, with exactly one of `output` and `error`, for every metric and every such record; a run of the suite that fails given with a canary or a timeline; a history of `histories` of a record whose run did not complete or fail, that does not begin with `run.started` with the input of the record, does not end with its last event in `run.completed` or `run.failed` as the observation does, or has an `agent.tool-call-completed` without its request (an `agent.tool-call-failed` without one is a rejected call, which gives no tool call); `baseline` is missing where the baseline channel points to another version than the candidate, given where it does not, names another version than the channel's, names a version that is no manifest of the case, has not exactly one of `scores` and `interrupted`, does not give exactly the metrics of the suite, or does not name every record as `interrupted`; with `given.gate`, an `expect.gate` without it or the reverse, a gate with a canary or a timeline, an `earlier` result of another gate, no one policy for the environment that requires the gate, a gate that lists a suite the case does not hold, suites the gate lists for the version other than the suite of the case and those of `gate.suites`, and a further suite with a baseline or whose run does not hold together as that of the suite of a case; and, for the analysis of a canary, an `expect.verdict` without `given.canary` or the reverse, a channel without a canary of the version `target`, no one policy with a canary analysis for the environment, an analysis whose `window` is not a duration greater than zero, an analysis that does not list the suite, lists a suite the case does not hold or another suite that targets the canary, a record with `expected`, and a record whose `id` has a bucket that assigns it to the version of the channel rather than to its canary at the percentage the environment gives ([H-ROLL-4](../semantics/host/rollouts.md#assignment)); for a canary history, an `expect.windows` without it or the reverse, an `until` not later than `moved`, a change of the analysis not later than the one before or not before `until`, a change that changes nothing in force, an analysis of a change whose window is not greater than zero or whose suites do not hold, a policy that is not the policy as last applied, a run given twice, a run that ended before `moved` or at or after `until`, runs that are not the records of the dataset, a time within a leap second, a run that ended after a window that promoted or aborted the canary, and analysed windows of which none has a run (`PGC016`); for a timeline of drift, an `expect.breaches` without `given.timeline` or the reverse, a case with both a timeline and a canary, no one policy with a drift gate for the environment, a drift gate on another suite or on a metric the suite does not have, a version `target` that is neither the version nor the canary version of a channel, a run of a timeline of a version that is only the canary version of channels whose bucket assigns it to none of those canaries, a timeline that does not end after it begins, a run of the timeline given twice, a run that ended before `from` or at or after `until`, a sampled run that does not give an answer of exactly the drift metrics, a run that is not sampled and gives answers, an answer of a run without exactly one of `output` and `error`, a run without an `observation` when the drift gate names `branches`, `toolCalls` or `tokens`, an `input` of a run that does not have the input type of the version, scheduled re-evaluations given when the drift gate does not re-evaluate or not one for each window that ends by `until`, a re-evaluation that does not give an observation of every record whose run ended or an answer of every drift metric for each and of no other, and a time of the timeline or a bound of an expected window within a leap second, `23:59:60` (`PGC016`). The suite without an eval case, without an eval case that gives a timeline, a history, a gate or a run of a suite that fails, without a run of a canary whose assignment is checked, with timelines that end before any window does, without a live run that is not sampled, a scheduled re-evaluation or a window compared with a distribution baseline, and eval cases that give no record or no answer in all, are findings too (`PGC016`);
- a case that cites no rule of evaluation, or a rule that is not an `H-EVAL-n` rule that a chapter under `semantics/host/` defines or, in a case that analyses a canary, an `H-ROLL-n` rule that the table of its chapter lets an eval case show or, in a case that gives a timeline, an `H-DRIFT-n` rule; and chapters that define no rule of evaluation (`PGC017`);
- a score — of `given.baseline`, of `expect.metrics`, of the cases of `expect.record` or of the metrics of `expect.breaches` — that is not an exact score in its one form: not `0`, `1`, a decimal fraction without a trailing zero or a fraction in lowest terms that has no finite decimal expansion, or greater than 1 (`PGC018`);
- an expectation that differs from the score record that the [rules of evaluation](../semantics/host/evaluation.md) give for the data of the case (`PGC019`). The command computes it independently of the case, with exact rational arithmetic: each answer read against the output type of the skill, the aggregates, the thresholds, the nearest-rank latencies, the budgets, the baseline and the verdict, and, for a canary, the verdict of the window ([H-ROLL-7](../semantics/host/rollouts.md#analysis-of-a-canary)), and for a canary history every window that ends by `until` and is not ended by a change of the analysis, from the later of the move and the analysis coming into force ([H-ROLL-5](../semantics/host/rollouts.md#analysis-of-a-canary)), its runs, and its verdict under the analysis in force when it began, up to the first that promotes or aborts, with the score record of the last that has runs; for a timeline, every window that ends by `until`, its runs, its verdict and the drift of each metric, and the events `drift.breached` the [rules of drift](../semantics/host/drift.md) record, with the windows compared as instants; for a run of the suite that fails, that `passed` is false and that neither `metrics` nor `record` is expected; for a history, the observation [H-EVAL-2](../semantics/host/evaluation.md#running-a-suite) derives from it, its cost apart, at `/given/observations/<record>`; and for a gate, its result and whether it passes the policy ([H-EVAL-15](../semantics/host/evaluation.md#the-verdict-and-the-score-record)). Every latency, amount and minimum count is read as the integer it is, however it is written. The code of the windows is in `src/pgspec/drift.py`, of the observations in `src/pgspec/observations.py`. The pins of a history are checked as those of a decide case (`PGC007` to `PGC009`).
- a metric of the [standard library](../library/README.md) that is not as the library holds it, or an answer that differs from its definition (`PGC020`). A metric is of the library when its skill names the adapter `std/metric`; the skill must then be the skill of `library/std/skills/` of the same name and version, with the same content. For every answer of such a metric with an `output`, the command computes the definition of the metric ([library/std/metrics.md](../library/std/metrics.md)) for the record and its observation, with exact rational arithmetic, cuts it to six places as the definition does, and compares `{"score": …}` with the output as JSON data. A failed call is an answer that the definition does not decide and is not recomputed. `schema-validity` reads every pattern of the schema as ECMA-262 with the flag `u`; the command gives a pattern its ECMA-262 meaning in Python's `re` for the portable subset of the type profile, with `\s` and `\S` as ECMA-262 has them, widened by lookahead and by lookbehind of a fixed length, and reports an answer that needs any other pattern — valid ECMA-262 or not, such as a named group, a backreference or `\p{…}` — as one it cannot compute, rather than computing it by the meaning `re` gives the pattern. No `format` is asserted. A library that lacks one of the eight metrics, and a suite in which no answer of a metric of the library is recomputed, are findings too. The code is in `src/pgspec/std_metrics.py`.

The eval scenarios under `conformance/selftest/eval/independent/`, the [independent expectations](../conformance/README.md#independent-expectations-for-evaluation-rollouts-and-drift) for evaluation, canaries and drift, are checked as the eval cases of the suite are, with the same findings (`PGC016` to `PGC020`); they count in no other number of the summary and cite no rule for the coverage report. A directory without one is a finding (`PGC016`). The scenarios of that directory whose names begin with `http-` are checked by `pgspec api` as independent http sequences.

Its summary line counts what it checked: `pgspec evals: 0 findings; 113 eval cases, 368 records, 399 answers of metrics, 67 answers of standard metrics recomputed, 11 analyses of a canary, 4 windows of canary histories derived, 37 runs of a canary assigned to it by their buckets, 19 timelines of drift with 50 windows and 17 breaches recomputed, 7 live runs left out of a sample, 3 scheduled re-evaluations, 6 windows compared with a distribution baseline, 2 observations derived from histories, 9 results of gates recomputed, 4 runs of a suite that fail, 32 of 43 rules of evaluation, of canaries and of drift cited, 48 independent eval scenarios checked`. `scripts/verify.sh spec` runs it after `pgspec api` and fails when it reports a finding or counts no eval case; no eval case with a canary history whose windows are derived is a finding too (`PGC016`). That every rule of evaluation is cited by an eval case — its chapter lists none as engine-tested — is checked by `pgspec generate`, as for the other rules of the host.

### Assignment vectors

`src/pgspec/rollouts.py` computes the bucket of a run and the version a run started through a channel is assigned to ([H-ROLL-3 and H-ROLL-4](../semantics/host/rollouts.md#assignment)); `pgspec api` uses it for the http cases that fix the identifier of a run. `tests/test_rollouts.py` reads the table of test vectors that follows the marker `<!-- assignment-vectors -->` in `semantics/host/rollouts.md` and computes every row again: the first eight bytes of the hash, the integer, the bucket, and the pointer at each percentage of the header. It fails when the marker or the table is missing, when the table has fewer than ten rows, no column for 0 % or for 100 %, or no bucket exactly at the threshold of one of its percentages, and at any cell that differs from what it computes.

### Packages

A *package* is a directory under `examples/packages/` or under `library/` with a descriptor
`processgrid.yaml` ([docs/manifests/package.md](../docs/manifests/package.md)): the worked
packages, and the package `std` of the [standard library](../library/README.md), which is
informative but checked like them. The summary line counts the files of the packages
checked, and separately those under `library/`; `scripts/verify.sh spec` fails when no
file under `library/` was checked. Its
manifests are the files that the descriptor's `manifests` selects — a listed file, or every
`.yaml` and `.yml` file under a listed directory — or, without `manifests`, every such file
of the package except the descriptor. Every package is checked as a whole:

- the descriptor is a `Package` manifest and no other manifest of the package is one; no
  package lies inside another (`PGE012`);
- every manifest is validated against the schema of its kind: the `kind` of the envelope
  selects the schema through `schemas/index.json`, by its name in kebab-case, so that
  `EvalSuite` is checked against the entry `eval-suite`. A kind that is not a manifest kind,
  or has no entry, is a finding (`PGE010`), and so is every schema diagnostic, reported
  as `PGE010` followed by the `PGS` code;
- the lockfile `processgrid.lock`, required when the package has dependencies, is validated
  against the entry `lockfile` (`PGE010`); it names the package of its descriptor, pins
  exactly the packages of the dependency graph, each at a version in the range of every
  direct dependency (`PGE012`), and every package it pins is a package under
  `examples/packages/` or `library/` of that version (`PGE011`) whose package digest is the one recorded
  (`PGE014`);
- the `references` of the lockfile are exactly the references that the manifests of the
  packages of the graph, the package itself included, make to a manifest of another
  package, one entry for each `from`, `kind` and `reference`, where `kind` is the kind of the
  manifest the reference resolves to: an entry that no manifest makes, an entry recorded
  twice, a reference without an entry, and an entry with another `kind`, `package` or
  `version` than the reference resolves to are findings (`PGE013`), and so is a `digest`
  that is not the manifest digest of that version (`PGE014`). The digests are computed by
  the digest rule of [docs/versioning.md](../docs/versioning.md); a test,
  `tests/test_package_digests.py`, recomputes the package digests apart from the checker;
- the dataset of every `EvalSuite` is JSON Lines with at least one record, each record valid
  against the entry `eval-record` (`PGE010`, at the line) and with an `id` that no earlier
  record has (`PGE012`).

Every reference of the package resolves (`PGE011`, at the reference):

- every `name@range` — of the steps of a process, sub-graphs included, of the elements of a
  composite skill, of the skills and guardrails of an agent, of the source of a condition
  trigger, and of the target and metrics of a suite — names a manifest that the manifest
  can see, of a kind the position allows and of a version in the range, by the grammar and
  meaning of ranges in [docs/manifests/common.md](../docs/manifests/common.md#version-ranges).
  A manifest sees every manifest of its own package and the exported manifests of the
  packages under `examples/packages/` and `library/` that its package depends on directly, as
  [docs/manifests/package.md](../docs/manifests/package.md#exports-and-resolution-of-references)
  defines; a name that only a dependency's private manifest has is reported as not
  exported. A reference that matches manifests of more than one kind, or that manifests of
  more than one package make visible, is ambiguous; otherwise it resolves to the highest
  version in the range;
- every `$ref` in a type position names a schema file of the package, resolved against the
  directory of the manifest, and the definition its fragment names; the references inside
  that file are followed in the same way. A reference `#/$defs/<name>` names a definition
  of the type it is written in;
- every file reference `{file: …}` names a file of the package, and so do the `source`
  of a code skill and every file it includes;
- the `model.connection` and the endpoint connection of a skill are keys of its
  `connections`;
- every environment binds each connection to a `Connection` of the package, binds every
  local name that a skill, an agent or the judge of a suite of the package uses, to a
  connection of the type it needs, and points each channel at a version of a process or an
  agent that the package holds;
- the target of a trigger, and the process a `state` trigger watches, is a process of the
  package, and the channel of the target and of the baseline of a suite is one that an
  environment of the package has;
- the environments, suites and drift metrics a policy names — the suites of its gates and of
  its canary analysis among them — and the names the descriptor exports, are manifests of the
  package.

The check is the part of the static rules that needs no type of an expression and no
engine. The other static rules of the chapters are not checked here.

### Formatting

Every JSON and YAML file must be in canonical form; see below.

### Generated files

`pgspec generate` writes three kinds of files, each from files of the repository alone and
in a fixed order, so that the same tree always gives the same text:

- `conformance/cases/validation/validation-assignability-*.yaml`, one validation case for
  every pair of `spikes/schema-profile/pairs/*.yaml` (`src/pgspec/pairs.py`); a committed
  case of that prefix that no pair gives any more is removed. A tree without the directory of pairs keeps the
  committed cases of that prefix as they are;
- `conformance/results/schema-level.json`, the result of running the suite, in the
  conformance result format: `pass` or `fail` for every schema-level validation case, and
  `skip` with the reason for every other case;
- `conformance/COVERAGE.md`, the coverage report (`src/pgspec/coverage.py`). It discovers
  the cases of every type and the rule identifiers of `semantics/`; nothing in it is
  listed by hand except the reasons why an engine-specific code has no case, and why a
  code of the control API that the case format cannot express has none (`FORMAT_LIMITS`).
  Generation fails when a code of the area `A` that an engine reports is expected by no
  case and has no such reason, and when a reason is written for a code a case expects or
  for no code of the registry. Its section
  on the rules of the host lists, for every rule `H-...` of `semantics/host/`, the cases
  that cite it — eval cases for a rule of evaluation `H-EVAL-n`, http, eval or decide
  cases for a rule of rollouts `H-ROLL-n`, http cases for every other — or the reason from the table that follows the marker `<!-- engine-tested -->`
  in its chapter. A citation by a case of the other type does not count. Generation fails
  when a rule of the host is cited by no case of its type and not in that table, is in
  both, when the table names a rule no chapter defines or a case cites one, when a row of
  the table is malformed or the table is empty, and when the semantics define no rule of
  the host.

Every run prints the number of rules of the host, how many http and eval cases cite and
how many are engine-tested.

```sh
uv run --project tools pgspec generate               # write them into the repository
uv run --project tools pgspec generate --check       # report every file that differs
uv run --project tools pgspec generate --out DIR     # write them under DIR instead
```

`--check` prints one line per file that is missing, differs (with the start of a unified
diff) or is stale, then a summary line, and exits with status `1` when there is any.
`scripts/verify.sh spec` runs it after `pgspec check`.

## Numbers

A number keeps the exact value it is written with, in JSON and in YAML alike, from the
file to the verdict of the validator. It is never converted to a binary floating-point
number, so `9007199254740993.0` and `9007199254740992` stay different, `0.3` is a
multiple of `0.1`, and `1e400` is an ordinary finite number.

- Two numbers are equal when they are mathematically equal: `1`, `1.0` and `10e-1` are
  the same value for `const`, `enum` and `uniqueItems`.
- A number without a fractional part is an integer however it is written: `1.0` and
  `1e2` satisfy `type: integer`, in a document and in a schema keyword such as
  `minLength`.
- `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum` and `multipleOf` are
  decided exactly, whatever the size of the numbers.
- The one limit is the exponent: a number whose exponent has more than eighteen digits
  is reported as a finding (`PGD002` in JSON, `PGD005` in YAML) and never approximated.

## Diagnostics of a schema violation

A diagnostic is a pair of a code and a JSON pointer. Which diagnostics a schema violation
gives — the code of each violated keyword, the value each points at, and the reduction of
the failures of a validator, unions included, to one diagnostic for each mistake — is
specified in
[Diagnostics of a schema violation](../docs/diagnostics.md#diagnostics-of-a-schema-violation).
The checker applies those rules wherever it validates a document against a schema: to
the invalid examples and their sidecars, to the validation cases it executes, and in
`pgspec validate`. The codes are read from `schemas/common/schema-diagnostics.json`.

When an `anyOf` is reported as `PGS019` at an object, the checker gives `expected` and
`fix` as
[The diagnostic of an unmatched union](../docs/diagnostics.md#the-diagnostic-of-an-unmatched-union)
requires, and `pgspec validate` reports them.

## Canonical form

**JSON**

- UTF-8, no byte order mark, line feed line endings;
- 2-space indent, one member or item per line, `": "` after a key, no space before a
  comma, empty objects and arrays as `{}` and `[]`;
- no trailing whitespace; exactly one newline at the end of the file;
- member order is kept as written;
- numbers are kept as written; strings are written with the shortest escapes, non-ASCII
  characters literally;
- duplicate keys, `NaN` and `Infinity` are errors.

`pgspec fmt` rewrites a JSON file into this form.

**YAML**

- UTF-8, no byte order mark, line feed line endings;
- 2-space indent: a block mapping or block sequence nested in another starts exactly two
  columns to the right of it. A sequence that is the value of a key is indented too:

  ```yaml
  steps:
    - name: first
      uses: something
  ```

  Flow collections (`[a, b]`, `{a: b}`) and multi-line scalars are not measured;
- no tab characters; no trailing whitespace; exactly one newline at the end of the file
  (an empty file is fine);
- the file must parse, and every mapping key must be unique.

`pgspec fmt` fixes YAML line ends only — trailing whitespace, carriage returns, a byte
order mark, the final newline — and leaves everything else, comments included, exactly as
written. It does not re-indent: indentation and tab findings need a manual edit. A fix
that would change the data (trailing spaces inside a block scalar) is not applied and the
finding stays.

YAML is read by the YAML 1.2 core schema: only `true`, `True`, `TRUE`, `false`, `False`
and `FALSE` are booleans, `yes`, `on`, `tRUE` and `2024-01-01` are strings, `010` is the integer ten. Content that JSON cannot hold
is an error: keys that are not strings, `.inf`, `.nan`, custom tags and, for examples,
cases and schemas, more than one document in a file.

A scalar with an explicit tag of the core schema must have a form of that type, or it is
an error (`PGD005`) and not a conversion: `!!null` takes the empty scalar, `~`, `null`,
`Null` and `NULL`; `!!bool` takes `true`, `True`, `TRUE`, `false`, `False` and `FALSE`;
`!!int` takes a decimal, `0o` octal or `0x` hexadecimal integer; `!!float` takes a decimal
number with or without a fraction or an exponent; `!!str` takes anything.

**Exempt files.** Lockfiles of other tools (`*-lock.json`, `*.lock.json`, `*-lock.yaml`, …)
and files under `.github/` are neither checked for canonical form nor rewritten, but they
must still parse. The lockfile `processgrid.lock` of a package is not exempt: it is YAML,
and is checked and rewritten as every other YAML file is.

## Finding codes

| Code | Meaning |
| --- | --- |
| `PGT001` | the files of the repository cannot be listed (not a git work tree, or no git) |
| `PGT002` | the diagnostics table is missing or malformed |
| `PGT003` | internal error: the checker stopped on an error it does not handle (exit status `3`) |
| `PGD001` | file cannot be read or is not UTF-8 |
| `PGD002` | invalid JSON |
| `PGD003` | invalid YAML |
| `PGD004` | duplicate key |
| `PGD005` | YAML content that is not JSON data |
| `PGF001` | JSON file not in canonical form |
| `PGF002` | trailing whitespace |
| `PGF003` | tab character |
| `PGF004` | missing or repeated newline at the end of the file |
| `PGF005` | indentation is not two spaces |
| `PGF006` | carriage return or byte order mark |
| `PGM001` | schema is not valid under the meta-schema, or holds a regular expression the validator cannot use |
| `PGM002` | `$schema` is missing or not the 2020-12 dialect |
| `PGM003` | `$id` is not the base URI plus the file path, is not a URI reference, or an embedded `$id` repeats another identifier |
| `PGM004` | `title` is missing or empty |
| `PGM005` | `description` is missing or empty |
| `PGM006` | `$ref` does not resolve to a valid schema inside the repository, or a dynamic reference keyword is used |
| `PGM007` | `format` value the checker does not assert |
| `PGM008` | schema under `schemas/`, `conformance/` or `benchmarks/` is outside the type profile |
| `PGM009` | `normalised` schema of a normalisation pair is outside the type profile |
| `PGM010` | `code` of a normalisation pair is not in the registry of diagnostic codes |
| `PGM011` | the normalisation pairs, or a file they are checked against, are missing, empty or malformed, or there are no pairs |
| `PGM012` | a rule or rejection of normalisation is cited by no pair, a pair cites one the chapter does not number, or the emitted schema of a rejection is a profile schema |
| `PGE001` | example is not in a directory listed in the index |
| `PGE002` | the index is malformed or names a missing or invalid schema |
| `PGE003` | valid example violates its schema |
| `PGE004` | invalid example is valid |
| `PGE005` | invalid example has no sidecar |
| `PGE006` | sidecar is malformed |
| `PGE007` | expected diagnostic was not produced |
| `PGE008` | produced diagnostic is not in the sidecar |
| `PGE009` | sidecar without an example |
| `PGE010` | file of a package violates the schema of its kind, or its kind selects no schema |
| `PGE011` | reference of a package does not resolve to what the package can see |
| `PGE012` | package is malformed: descriptor, manifest list, lockfile or dataset |
| `PGE013` | lockfile does not record the references between the packages of its graph as they resolve |
| `PGE014` | digest in a lockfile is not the digest of the content it names |
| `PGC001` | conformance case violates the case schema, or cannot be checked because the case schema is missing or not valid |
| `PGC002` | conformance case has the `id` of another case |
| `PGC003` | case of the suite does not lie at `cases/<type>/<id>.yaml` |
| `PGC004` | expected diagnostic of a validation case does not name a manifest or file of the case |
| `PGC005` | conformance case gives an empty map of manifests |
| `PGC006` | schema-level validation case of the suite is not met by schema validation |
| `PGC007` | packages of a decide case do not put every manifest into exactly one package |
| `PGC008` | process or resolution pinned by a decide case is not what its manifests give |
| `PGC009` | pin carried by an event or a command of a decide case is not that of its reference |
| `PGC010` | validation case omits `PGV058` for a number of a manifest that canonical JSON changes |
| `PGC011` | request of an http case of the suite is no operation of the control API |
| `PGC012` | request of an http case does not validate against its operation, or, when marked `outsideContract`, validates at the part the mark names or fails anywhere else |
| `PGC013` | expected response of an http case is not declared by its operation, its body does not validate against the declared one, or the case expects a number of responses other than its number of requests |
| `PGC014` | http case gives a secret, or the value of one, for an environment whose manifest has no secret store |
| `PGC015` | gate result of an http case is stored against the digest of no version of the registry of the case |
| `PGC016` | given of an eval case names what the case does not hold, or lacks an observation or an answer that a run of its suite needs; or the suite has no eval case, or none with a timeline of drift, a history, a gate or a run of a suite that fails |
| `PGC017` | eval case cites no rule of evaluation, or one that no chapter of the host defines |
| `PGC018` | score of an eval case is not an exact score in its one form |
| `PGC019` | expectation of an eval case is not the score record the rules of evaluation give, or none for a run of a suite that fails, the observation a history gives, the result of a gate, the verdict or the windows the rules of canaries give or the events the rules of drift give |
| `PGC020` | metric of the standard library in an eval case is not the skill the library holds, or an answer the case records for it is not what its definition gives or one the checker cannot compute; or the library lacks a metric, or no eval case records an answer of one |
| `PGC021` | event of the history of a decide case of the suite or of an independent decide scenario, or of a history of `given.histories` of an eval case, eval self-test or independent eval scenario, is not an event of a run by the event schema |
| `PGO001` | the control-API contract is missing, cannot be read, is not an object or has no operation; or an http case, the suite or the independent expectations send no request |
| `PGO002` | the contract is not a valid OpenAPI 3.1.1 document |
| `PGO003` | `$ref` of the contract does not resolve inside the specification |
| `PGO004` | operation has no `operationId`, or one that is not unique |
| `PGO005` | operation has no success response |
| `PGO006` | operation has no error response |
| `PGO007` | error response does not carry the error body `Errors` |
| `PGO008` | operation that changes state does not take the idempotency key, or a list does not take the cursor and the limit |
| `PGO009` | component schema, property or parameter of the contract has no description |
| `PGO010` | object schema of the contract does not state `additionalProperties` |
| `PGO011` | contract uses `webhooks`, `callbacks`, `$id`, or a path item the lint cannot follow |

`PGS…` codes are the diagnostics of schema violations and are defined by the table, not
by the tool.

## Verifying a change

`scripts/verify.sh` is the one definition of green. The git hooks and the CI workflow
call it and add nothing of their own.

```sh
scripts/verify.sh              # every check
scripts/verify.sh lint spec    # the named checks
make help                      # the same through make: verify, lint, test, fmt, sync, hooks
```

| Check | Runs | Needs |
| --- | --- | --- |
| `lint` | `ruff check`, `ruff format --check` | uv |
| `types` | `pyright`, `mypy` | uv |
| `tests` | `pytest` | uv, Node.js for the tests that run the code of the worked packages, and shellcheck and actionlint for the tests of the script itself |
| `spec` | `pgspec check` | uv |
| `shell` | `shellcheck scripts/*.sh` | shellcheck |
| `workflows` | `actionlint` over `.github/workflows/` | actionlint |
| `spikes` | the `verify.sh` of every spike in `spikes/` | uv, Node.js, npm |
| `benchmarks` | lint, types, tests and the conformance result of `benchmarks/authoring/checker/` | uv |

Each check prints one line, `PASS|FAIL  <name>  <summary>`, and the run ends with a
verdict line naming the revision (with `-dirty` when the work tree has changes). The exit
status is `0` when everything passed, `1` when a check failed and `2` for an unknown
check name. A tool that is not installed fails the check that needs it. The full output
of each check is kept in a log file whose path is printed on failure: under
`.verify-logs/` when git ignores that directory, otherwise under `${TMPDIR:-/tmp}`.

`make hooks` installs the git hooks: `lint`, `spec`, `shell` and `workflows` run before a
commit, `types`, `tests`, `spikes` and `benchmarks` before a push.

`scripts/forbidden-terms.sh` is separate from the checks above: given a list of terms in
the environment variable `FORBIDDEN_TERMS`, it fails when a tracked file or a commit
message contains one.

## Development

```sh
cd tools
uv sync --locked
uv run ruff check . && uv run ruff format --check .
uv run pyright && uv run mypy
uv run pytest
```

The tests build small temporary repositories and run with network access blocked.
