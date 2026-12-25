# RFC 0002: Quote expressions that contain a colon and a space

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-12
- Decided: 2026-12-12
- Supersedes: —
- Superseded by: —

## Summary

A string of a YAML manifest that holds an expression must be quoted when it contains `: ` or ` #`, or is written inside a YAML flow collection. When a YAML file cannot be parsed and the error falls on a line that holds `${`, the reading diagnostic `PGV001` carries a fix that says to quote the expression. For authors of manifests, human or model, and for engines, which gain a defined fix. Not breaking.

## Motivation

The most frequent reason a manifest written by a model cannot be read at all is an unquoted expression:

```yaml
output:
  priority: ${ input.urgent ? 'high' : 'normal' }
```

YAML reads `${ input.urgent ? 'high'` as a plain scalar and the ` : ` after it as the start of a mapping value, which is not allowed there: the parser reports "mapping values are not allowed here". A map literal, `output: ${ {'vialId': input.vialId} }`, fails the same way, and an expression inside a flow mapping, `with: {sampleId: ${ input.sampleId }}`, breaks the mapping at the `{` of `${`. An expression that contains ` #`, such as `label: ${ 'vial #' + input.vialId }`, is worse: YAML takes ` #` and the rest of the line as a comment, so the file is read without an error, as `label: "${ 'vial"`, and the author gets a `${` without its closing `}` (`PGX007`) with no hint of the comment. The resulting diagnostic names a YAML construct the author did not mean to write, not the expression, and the specification says nowhere that the string must be quoted. Authors fix the symptom by trial; a model shown the parser's message often rewrites the expression instead of quoting it.

## Proposal

### Schemas and profiles

None. The rule is about the YAML text of a manifest, not about its data.

### Semantics

- The section [Reading a manifest](../docs/manifests/common.md#reading-a-manifest) gains a paragraph **Quoting expressions**: a string of a manifest written in YAML that holds an expression MUST be quoted when it contains `: ` or ` #`, or is written inside a flow collection, with an example of each. [Expressions in manifests](../docs/expressions.md#three-kinds-of-string) restates it for readers and links to it.
- [Diagnostics](../docs/diagnostics.md#quoting-an-expression) gains a normative section **Quoting an expression**: when a file of manifests cannot be parsed ([`PGV001`](../docs/validation.md#pgv001)) and the line on which the parser reports the error holds `${`, the diagnostic MUST carry a `fix` whose `description` says to quote the string that holds the expression on that line and names the line, without a `replacement`. When the line holds no `${`, the fix MUST NOT say to quote an expression. The fix template of `PGV001` in the catalogue refers to it. The introduction of the chapter now names this section as its one requirement.
- The authoring benchmark's [preamble](../benchmarks/authoring/preamble.md) and its three guides state the same rule, each with an example in its language. The benchmark is informative and is to be measured again.

The code, the severity and the location of `PGV001` do not change. An unquoted ` #` makes no parse error, so it gets no quoting fix: the truncated string is reported as `PGX007` at the string, as any `${` without its `}` already is, and [Quoting an expression](../docs/diagnostics.md#quoting-an-expression) says so. Neither the trigger of the `PGV001` fix nor `PGX007` is extended.

### Conformance

New validation cases, each given as a file of text so that it is read by the rules of reading:

- `validation-reading-unquoted-conditional`: `priority: ${ input.urgent ? 'high' : 'normal' }`, `PGV001` at `""`.
- `validation-reading-unquoted-object-literal`: `output: ${ {'priority': …} }`, `PGV001` at `""`.
- `validation-reading-unquoted-expression-in-flow-mapping`: `output: {priority: ${ … }}`, `PGV001` at `""`.
- `validation-reading-quoted-conditional` and `validation-reading-quoted-object-literal`: the same, quoted; valid.
- `validation-reading-unquoted-comment-in-expression`: `label: ${ 'vial #' + input.vialId }`, read as `${ 'vial`, `PGX007` at the string.
- `validation-reading-quoted-comment-in-expression`: the same, quoted; valid.
- `validation-reading-colon-outside-expression`: `description: Sets the priority: high or normal`, `PGV001` at `""`; the line holds no `${`, so no quoting fix.

The case format compares the `code`, `pointer`, `source` and `severity` of a diagnostic, not its `fix`, so the presence or absence of the quoting fix is stated in the `description` of each case and is not checked by a runner. No existing case changes.

### Examples

The cases above: the quoted conditional is a valid manifest; the unquoted one is invalid with `PGV001`. The example in [Reading a manifest](../docs/manifests/common.md#reading-a-manifest) and the diagnostic in [Quoting an expression](../docs/diagnostics.md#quoting-an-expression). No schema changes, so `examples/` is unchanged.

## Compatibility

No manifest changes validity: a manifest that violates the new MUST is one that YAML cannot read, or that is read as other data than the author meant, both already the case. An engine that conforms to 0.1.0 still passes every case, because the `fix` of a diagnostic is not compared; it does not meet the new requirement on the fix until it adds it. Wording of `fix.description` is not stable, so a program that consumes diagnostics is not affected. Not breaking under [the conventions](../docs/conventions.md#breaking-changes).

## Alternatives

- **Only document the rule**, without a fix. The diagnostic would still talk about mappings, which is the problem.
- **A quoting fix on `PGX007`** when the line of the manifest's text that holds the cut-off `${` also holds ` #`. It would help the author, but it needs a second trigger defined on the text of a file whose data was read, while `PGX007` is reported at a pointer into the data. Left out to keep the change small; the rule and its example say what to do.
- **A new code** for an unquoted expression. It would need a reliable way to tell, from a parse error, that an expression caused it; the line test is a heuristic good enough for a suggestion but not for a code whose meaning must be stable. Rejected.
- **A replacement in the fix.** A replacement addresses data with a pointer; a file that cannot be parsed has no data. Not possible in the format.
- **Compare `fix` in validation cases.** Its wording is unstable by design; comparing it would need a new, stable member. Left out.

## Security and privacy

None.

## Unresolved questions

None.

## Decision

—
