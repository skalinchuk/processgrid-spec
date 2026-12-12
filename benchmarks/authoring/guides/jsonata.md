# Expression language: JSONata

The expressions inside `${ … }` are written in JSONata. Before anything runs, every field name an expression reads along a path is checked against the JSON Schemas of the scopes; a name the schemas do not have makes the manifest invalid. The expression is then evaluated against one document whose members are the scopes. Do not call `$now()`, `$millis()` or `$random()`: an expression must give the same value every time.

## Where expressions go

Write the expression between `${` and `}`; spaces around it are ignored. A whole value has the value of its expression: `${ steps.weigh.output.grams > 0.5 }` is a boolean, `${ input.samples.sampleId }` a list of strings (or one string, see Lists). In a template, each embedded expression must give a string, a number or a boolean; numbers are written in the shortest form (`0.5`, `100`), booleans as `true` and `false`. Never put an object or a list into a template; build the text with `&` or `$string()` instead. A condition must give `true` or `false`; a string, a number or nothing at all is not a condition. In YAML, quote the string when the expression contains `: `, as a conditional and an object constructor do, or ` #`, or sits inside a YAML flow collection: `priority: '${ input.urgent ? "high" : "normal" }'`, `output: '${ {"vialId": input.vialId} }'`, `label: '${ "vial #" & input.vialId }'`; unquoted, the `: ` ends the YAML string and the file cannot be read, and the ` #` starts a YAML comment that cuts the expression off.

## Scopes

`input`, `state`, `steps.<id>.output`, the map item (`item` or the name in `as`) and, in a trigger, `trigger` are the top-level fields of the document. Select fields with `.`: `steps.inspect.output.maxCelsius`, `trigger.payload.severity`. A property whose name is not a plain name is quoted with backticks: ``input.`lot-number` ``. A step identifier with a hyphen does not exist; step identifiers are lower camelCase. `$` is the current context and `$$` the whole document, so inside a filter `$$.input.minimumGrams` reads the input. Numbers have one type: integers and decimals are both binary floating point.

## Literals and operators

Strings are `"…"` or `'…'`; numbers `3`, `-70`, `8.5`; booleans `true`, `false`; `null`; arrays `["blood", "serum"]`; objects `{"sampleId": input.sampleId, "grams": 2.5}`. Operators: `=`, `!=`, `<`, `<=`, `>`, `>=`; `and`, `or`; `$not(x)` for negation (there is no `!` operator); `+`, `-`, `*`, `/` (`5 / 2` is `2.5`), `%`; `&` joins strings; `in` tests membership in an array: `input.matrix in ["blood", "serum"]`; `c ? a : b` gives a conditional value. Arithmetic on integers and decimals mixes freely.

## Conditions

Combine with `and`, `or` and `$not()`, and group with parentheses: `(s.severity = "critical" or s.severity = "warning") and $not(s.muted)`. One of several values: `input.matrix in ["blood", "serum"]`. An array contains a value: `"urgent" in input.tags`. Equality is a single `=`. A comparison in which one side has no value (an absent field) is `false`, for `=` and for `!=` alike: `input.missing != "routine"` is `false`, not `true`. `and`, `or`, `$not()` and `?:` treat values by truthiness: an empty string, `0`, `null`, an empty array and no value count as false.

## Absent and null fields

A field that the schema does not list in `required` may be absent; reading it gives no value (undefined), which is not `null`. Test presence with `$exists()`: `$exists(input.coupon)`, `$exists(input.note) ? input.note : "none"`. Do not test presence by truthiness: `input.note ? input.note : "none"` replaces an empty note `""` too. A nullable field (`type: [string, "null"]`) is present and may be `null`; test it with `= null`: `input.closedAt = null ? "open" : input.closedAt`. `$exists()` is `true` for a field that is `null`. An expression whose whole result is undefined has no value; make sure every expression has a value for every input, with a default where a field may be absent. A plain path that is the whole value of a member of an object may read an optional field; when it is absent the member is left out.

## Lists

- filter: `input.vials[cracked = false]`; inside the brackets, field names refer to the item, and `$$` to the document: `input.samples[grams >= $$.input.minimumGrams]`;
- project: `input.samples.sampleId`; filter then project: `steps.all.output[ok = false].sampleId`;
- **one item is not a list**: a path or a filter that selects exactly one item gives that item, not an array of one, and selecting none gives no value, not `[]`. Where a list is required — the `items` of a map, a member of type array — wrap the expression in an array constructor: `[input.vials[cracked = false]]`, `[xs[ok = false].sampleId]`; that gives `[]`, `[x]` or `[x, y]`;
- any, every: `$count(xs[value > upper]) > 0`; `$count(xs[$not(ok)]) = 0`; for a list of strings, `$` is the item: `$count(input.expected[$not($ in $$.state.received)]) = 0`;
- count: `$count(xs[ok])`; size and emptiness: `$count(xs)`, `$count(xs) = 0`;
- index: `xs[0]`, `xs[-1]` for the last; an index beyond the end gives no value;
- sum, greatest, least, average: `$sum(xs.value)`, `$max(xs.value)`, `$min(…)`, `$average(…)`; over an empty list the path gives no value and so do these functions, so write `$sum([xs.value])` to get `0`;
- distinct, concatenate, sort: `$distinct(xs)`, `$append(a, b)`, `$sort(xs)`.

## Strings

`$length(s)`, `$substring(s, 0, 5) = "TEMP-"` (starts with), `$contains(s, "E9")`, `$contains(s, /^[A-Z]{3}-[0-9]+$/)` (a regular expression), `$lowercase(s)`, `$uppercase(s)`, `$trim(s)`, `$split(s, ",")`, `$join(xs, ", ")`, `$replace(s, "a", "b")`. Join with `&`, which converts numbers: `"Total: " & input.total`. Comparisons of strings are case-sensitive. `$number("2.5")` parses; `$string(x)` writes.

## Numbers and money

Numbers are binary floating point: `0.1 + 0.2 = 0.3` is `false`. Money is an integer number of minor units (`totalCents`), so sums and comparisons of whole cents are exact; a limit of 500.00 EUR is `50000`. `$round(x, 2)` rounds, but does not make decimal arithmetic exact.

## Timestamps and durations

There is no timestamp type. Convert an RFC 3339 string to milliseconds since 1970 with `$toMillis(input.receivedAt)`; that compares instants across offsets, but only to the millisecond: digits of the seconds after the third decimal are dropped, so two times less than a millisecond apart become equal. Durations are numbers of milliseconds: 24 hours is `86400000`. Elapsed time: `$toMillis(input.receivedAt) - $toMillis(input.collectedAt) > 86400000`, exact when neither time has more than three decimals. Back to a string: `$fromMillis(ms)` gives a UTC time with milliseconds, `2026-03-01T10:00:00.000Z`. Never compare the strings themselves: times with different offsets do not sort as text.

## Building objects

An object constructor builds an object: `{"vialId": input.vialId, "volume": steps.measure.output.volume, "needsTopUp": steps.measure.output.volume < 5}`; keys are quoted strings. A member whose value is undefined is left out of the object. In a manifest the same can often be written as a YAML object whose members are whole values, which is simpler. `$merge([a, b])` merges objects.

## Unions

A value whose schema is an `anyOf` of objects told apart by a `const` member (the tag) is a union. Test the tag before relying on a field of one variant: `steps.scan.output.state = "error" and $substring(steps.scan.output.errorCode, 0, 1) = "W"`. Reading a field that the current variant does not have gives no value rather than an error, so a forgotten tag test is not reported; it silently gives `false` or no value.

## What the language cannot do

Exact decimal arithmetic cannot be written: numbers are binary floating point, and rounding is exact only for amounts with few decimals. Everything else the tasks need has an expression.

## Common traps

- `==`, `===`, `&&`, `||`, `!`: write `=`, `and`, `or`, `$not()`.
- A filter that selects one item gives the item, and none gives no value: wrap in `[ … ]` where a list is needed.
- `$sum`, `$max` of an empty path give no value: wrap the path in `[ … ]`, or give a default.
- An absent field compared with `!=` is `false`.
- Truthiness: `x ? x : d` replaces `""` and `0`; use `$exists(x)`.
- `$exists()` is `true` for `null`.
- Inside a filter a bare name is a field of the item; reach the scopes with `$$`.
- Comparing timestamps as strings; use `$toMillis()`.
- Trusting `$toMillis()` below a millisecond: it drops the further digits of the seconds.
- `+` does not join strings: use `&`.

## Idioms

| Need | Expression |
| --- | --- |
| Pass a field on | `input.sampleId` |
| Compare with a threshold | `steps.quote.output.totalCents > 50000` |
| One of several values | `input.matrix in ["blood", "serum"]` |
| Combine conditions | `input.urgent and (input.total > 100 or $not(input.known))` |
| Optional field with a default | `$exists(input.note) ? input.note : "none"` |
| Nullable field with a default | `input.contact = null ? "unknown" : input.contact` |
| Filter a list | `[input.samples[matrix != "air"]]` |
| Project a field | `[input.samples.sampleId]` |
| Count matching items | `$count(xs[ok])` |
| Every item | `$count(xs[value > upper]) = 0` |
| Largest value | `$max(xs.value)` |
| Sum of a list | `$sum([xs.value])` |
| Starts with | `$substring(input.code, 0, 5) = "TEMP-"` |
| Elapsed time | `$toMillis(input.end) - $toMillis(input.start) > 86400000` |
| Field of a union variant | `r.status = "fault" and r.faultCode = "E1"` |
| New object | `{"id": input.id, "ok": steps.check.output.ok}` |
