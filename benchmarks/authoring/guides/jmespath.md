# Expression language: JMESPath

The expressions inside `${ … }` are written in JMESPath, as its specification defines it (no extensions: no arithmetic operators, no `let`, no root reference). Before anything runs, every field name an expression reads along a path is checked against the JSON Schemas of the scopes; a name the schemas do not have makes the manifest invalid. The expression is then evaluated against one document whose members are the scopes.

## Where expressions go

Write the expression between `${` and `}`; spaces around it are ignored. A whole value has the value of its expression: `` ${ steps.weigh.output.grams > `0.5` } `` is a boolean, `${ input.samples[*].sampleId }` a list of strings. In a template, each embedded expression must give a string, a number or a boolean; numbers are written in the shortest form (`0.5`, `100`), booleans as `true` and `false`. Never put an object or a list into a template; build the text with `join()` or `to_string()` instead. A condition must give `true` or `false`; a string, a number or `null` is not a condition. In YAML, quote the string when the expression contains `: `, as a multiselect hash does, or ` #`, or sits inside a YAML flow collection: `output: "${ {vialId: input.vialId} }"`, `label: "${ join('', ['vial #', input.vialId]) }"`; unquoted, the `: ` ends the YAML string and the file cannot be read, and the ` #` starts a YAML comment that cuts the expression off.

## Scopes

`input`, `state`, `steps.<id>.output`, the map item (`item` or the name in `as`) and, in a trigger, `trigger` are the top-level fields of the document. Select fields with `.`: `steps.inspect.output.maxCelsius`, `trigger.payload.severity`. A property whose name is not a plain identifier is quoted with double quotes: `input."lot-number"`. A step identifier with a hyphen does not exist; step identifiers are lower camelCase. `@` is the current node. There is no way to reach the document from inside a filter or a function's expression argument: there only the current item is visible.

## Literals and operators

Raw strings are `'…'`. Every other literal is JSON in backticks: numbers `` `3` ``, `` `-70` ``, `` `8.5` ``; `` `true` ``, `` `false` ``, `` `null` ``; `` `["blood", "serum"]` ``. A bare `3` is not a number, a bare `null` is a field named `null`, and `"x"` is a field named `x`, not a string. Operators: `==`, `!=`, `<`, `<=`, `>`, `>=`; `&&`, `||`, `!`; `|` pipes a result into another expression. There are no arithmetic operators (`+`, `-`, `*`, `/`, `%`) and no conditional operator. A list of values is built with `['blood', 'serum']` (a multiselect list), an object with `{sampleId: input.sampleId}` (a multiselect hash).

## Conditions

Combine with `&&`, `||` and `!`, and group with parentheses: `(s.severity == 'critical' || s.severity == 'warning') && !(s.muted)`. One of several values: `contains(['blood', 'serum'], input.matrix)`. An array contains a value: `contains(input.tags, 'urgent')`. `&&` and `||` return one of their operands, not a boolean, and use truthiness (`false`, `null`, `""`, `[]` and `{}` count as false): `input.note && 'x'` gives `'x'` or the falsy note. Make every condition end in a comparison or a function that gives a boolean. `!` binds tighter than `.`: `!input.flag` is read as `(!input).flag`; write `!(input.flag)` or ``input.flag == `false` ``.

## Absent and null fields

A field that the schema does not list in `required` may be absent; reading it gives `null`, the same as a field that is `null`. Absent and `null` cannot be told apart. A comparison with an absent field compares `null`: `trigger.payload.priority == 'urgent'` is `false` when the priority is absent, and `trigger.payload.priority != 'routine'` is `true`. A default: `not_null(input.note, 'none')`, which keeps an empty string `""`. Do not use `input.note || 'none'`, which replaces `""` too. Compare with null as `` input.closedAt == `null` ``. A plain path that is the whole value of a member of an object may read an optional field; when it is absent the member is left out.

## Lists

- filter: ``input.vials[?cracked == `false`]``, `input.vials[?!cracked]`; inside the brackets, field names refer to the item, and only the item is visible;
- project: `input.samples[*].sampleId`; filter then project: `steps.all.output[?!ok].sampleId`; a filter or projection always gives a list, also of one item or of none;
- any, every: `` length(xs[?value > upper]) > `0` ``, `` length(xs[?!ok]) == `0` ``;
- count: `length(xs[?ok])`; size and emptiness: `length(xs)`, `` length(xs) == `0` ``;
- index: `xs[0]`, `xs[-1]` for the last; an index beyond the end gives `null`;
- sum, greatest, least, average: `sum(xs[*].value)` (`0` for an empty list), `max(xs[*].value)`, `min(…)`, `avg(…)`; `max` and `min` of an empty list give `null`; `max_by(xs, &value)` gives the item;
- sort, reverse, flatten: `sort(xs)`, `sort_by(xs, &grams)`, `reverse(xs)`, `xs[]`.

A filter cannot compare an item with a value outside it: `input.samples[?grams >= input.minimumGrams]` reads `input` of the item, which does not exist. Such a filter cannot be written.

## Strings

`length(s)`, `starts_with(s, 'TEMP-')`, `ends_with(s, '@example.org')`, `contains(s, 'E9')`, `join(', ', xs)`. Comparisons of strings are case-sensitive. `to_number('2.5')` parses; `to_string(x)` writes. There are no regular expressions, no case conversion and no substring.

## Numbers and money

Numbers are compared but never computed: there is no addition, subtraction, multiplication or division, only `sum()`, `avg()`, `abs()`, `ceil()` and `floor()`. A number literal is written in backticks: `` totalCents > `50000` ``. Money is an integer number of minor units (`totalCents`); a limit of 500.00 EUR is `` `50000` ``. `sum()` of decimals is binary floating point: `sum([0.1, 0.2])` is `0.30000000000000004`.

## Timestamps and durations

There are no timestamps and no durations. Times are strings, and strings do not order as instants: `2026-03-01T10:00:00+02:00` is before `2026-03-01T09:00:00Z` although it sorts after it. Elapsed time, and the order of times with different offsets, cannot be computed.

## Building objects

A multiselect hash builds an object: ``{vialId: input.vialId, volume: steps.measure.output.volume, needsTopUp: steps.measure.output.volume < `5`}``; keys are bare names. In a manifest the same can often be written as a YAML object whose members are whole values, which is simpler. `merge(a, b)` merges objects.

## Unions

A value whose schema is an `anyOf` of objects told apart by a `const` member (the tag) is a union. Test the tag before relying on a field of one variant: `steps.scan.output.state == 'error' && starts_with(steps.scan.output.errorCode, 'W')`. When the left side of `&&` is false the right side is not evaluated, so a function is never given the `null` of a missing field. Reading a field that the current variant does not have gives `null` rather than an error, so a forgotten tag test is not reported.

## What the language cannot do

There is no arithmetic, so nothing can be added, subtracted or scaled; no timestamps or durations; no regular expressions; no case conversion; no removal of duplicates; no lookup of a map by a key computed from another field; no conditional value except through `&&` and `||` with a truthy result; and no filter that compares an item with anything outside it, such as a field of the input or of the state. A task that needs one of these cannot be written in JMESPath.

## Common traps

- Bare numbers, `true`, `false` and `null`: write them in backticks.
- `"x"` is a field: a string is `'x'`.
- `=`, `===`, `and`, `or`, `not`: write `==`, `&&`, `||`, `!`.
- `&&` and `||` return operands, not booleans; end a condition in a comparison.
- `!input.flag` reads as `(!input).flag`: write `!(input.flag)`.
- `x || 'default'` replaces `""`, `0`, `false` and `[]` too: use `not_null()`.
- An absent field compared with `!=` is `true`.
- Inside a filter only the item is visible.
- Comparing times as strings.
- `max()` of an empty list is `null`.

## Idioms

| Need | Expression |
| --- | --- |
| Pass a field on | `input.sampleId` |
| Compare with a threshold | ``steps.quote.output.totalCents > `50000` `` |
| One of several values | `contains(['blood', 'serum'], input.matrix)` |
| Combine conditions | ``input.urgent && (input.total > `100` \|\| !(input.known))`` |
| Optional field with a default | `not_null(input.note, 'none')` |
| Nullable field with a default | `not_null(input.contact, 'unknown')` |
| Filter a list | `input.samples[?matrix != 'air']` |
| Project a field | `input.samples[*].sampleId` |
| Count matching items | `length(xs[?ok])` |
| Every item | ``length(xs[?value > upper]) == `0` `` |
| Largest value | `max(xs[*].value)` |
| Sum of a list | `sum(xs[*].value)` |
| Starts with | `starts_with(input.code, 'TEMP-')` |
| Elapsed time | not expressible |
| Field of a union variant | `r.status == 'fault' && r.faultCode == 'E1'` |
| New object | `{id: input.id, ok: steps.check.output.ok}` |
