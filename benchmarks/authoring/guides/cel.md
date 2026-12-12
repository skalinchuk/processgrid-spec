# Expression language: CEL (restricted profile)

The expressions inside `${ … }` are written in a restricted profile of CEL, the Common Expression Language. Every expression is type-checked against the JSON Schemas of the scopes it reads before anything runs; an expression that does not type-check makes the manifest invalid. Evaluation is pure: no clock, no loops, nothing but the scopes.

## Where expressions go

Write the expression between `${` and `}`; spaces around it are ignored. A whole value has the type of its expression: `${ steps.weigh.output.grams > 0.5 }` is a boolean, `${ input.samples.map(s, s.sampleId) }` a list of strings. In a template, each embedded expression must be a `string`, `int`, `double`, `bool` or string enumeration; an `int` or `bool` is written as by `string(x)`, a `double` in the shortest form (`0.5`, `100`). Lists, objects, `null`, timestamps and durations are never put into a template; convert them explicitly with `string(…)` where a conversion exists. A condition must have the type `bool`; nothing else counts as true. In YAML, quote the string when the expression contains `: `, as a conditional and a map literal do, or ` #`, or sits inside a YAML flow collection: `priority: "${ input.urgent ? 'high' : 'normal' }"`, `output: "${ {'vialId': input.vialId} }"`, `label: "${ 'vial #' + input.vialId }"`; unquoted, the `: ` ends the YAML string and the file cannot be read, and the ` #` starts a YAML comment that cuts the expression off.

## Scopes

`input`, `state`, `steps.<id>.output`, the map item (`item` or the name in `as`) and, in a trigger, `trigger` are variables. Select fields with `.`: `steps.inspect.output.maxCelsius`, `trigger.payload.severity`. A property whose name is not an identifier is read with an index: `input['lot-number']`. A step identifier with a hyphen does not exist; `steps.check-stock` reads as a subtraction. The types come from the schemas: `integer` is `int`, `number` is `double`, `string` is `string`, a string with `enum` is a string enumeration, `array` is a `list`, an object with `properties` is an object type whose fields are known, an object with only `additionalProperties` is a `map`. A field that the type does not declare cannot be read: it is reported before running.

## Literals and operators

Strings are `'…'` or `"…"`; integers `3`, `-70`; doubles need a point or exponent: `8.0`, `-70.0`, `1e3`; booleans `true`, `false`; `null`; lists `['blood', 'serum']`; maps `{'sampleId': input.sampleId, 'grams': 2.5}`. Operators: `==`, `!=`, `<`, `<=`, `>`, `>=` (one per comparison: `0 < x < 10` is an error, write `0 < x && x < 10`); `&&`, `||`, `!`; `+`, `-`, `*`, `/`, `%`; `in` for membership in a list or the keys of a map; `c ? a : b` for a conditional value. Arithmetic never mixes `int` and `double`: `input.quantity * input.unitPrice` with an integer and a number is an error; write `double(input.quantity) * input.unitPrice`, or `2.0` instead of `2`. Comparisons may mix them: `input.celsius > 8` is fine. `/` on integers truncates.

## Conditions

Combine with `&&`, `||` and `!`, and group with parentheses: `(s.severity == 'critical' || s.severity == 'warning') && !s.muted`. One of several values: `input.matrix in ['blood', 'serum']`. A list contains a value: `'urgent' in input.tags`. `&&` and `||` take only booleans: there is no truthiness, so `input.items ? … : …` or `input.note && …` are errors. A comparison of a string enumeration with a string that the enumeration does not contain is reported before running.

## Absent and null fields

A field that the schema does not list in `required` may be absent, and reading it without a test is an error. Test it with `has()`: `has(input.coupon)`, `has(input.flags) && 'urgent' in input.flags`, `has(input.note) ? input.note : 'none'`. The test narrows the field for the rest of `&&`, `||` and `?:`, left to right only: `x.f > 0 && has(x.f)` is rejected. For a deep optional path test each level: `has(input.order.shipping) && has(input.order.shipping.trackingId) ? input.order.shipping.trackingId : 'untracked'`. A nullable field (`type: [string, "null"]`) is present but may be `null`; test it with `!= null`: `input.closedAt != null ? input.closedAt : 'open'`. Comparing an optional, non-nullable field with `null` is an error: use `has()`. A plain path that is the whole value of a member of an object may read an optional field without a test; when it is absent the member is left out.

## Lists

The comprehension macros take an iteration variable as their first argument:

- filter: `input.vials.filter(v, !v.cracked)`;
- project: `input.samples.map(s, s.sampleId)`; filter then project: `xs.filter(r, !r.ok).map(r, r.sampleId)`;
- any, every: `xs.exists(r, r.value > r.upper)`, `xs.all(id, id in state.receivedIds)`; `all` of an empty list is `true`;
- count: `xs.filter(r, r.ok).size()`; size and emptiness: `size(xs)`, `xs.size() == 0`;
- index: `xs[0]`, an evaluation error when the list is too short, so guard it: `size(xs) > 0 ? xs[0].id : 'none'`;
- greatest and least: `math.greatest(xs.map(r, r.value))`, `math.least(…)`, also with several arguments `math.greatest(a, b)`; an empty list is an evaluation error;
- slice and distinct: `xs.slice(0, 3)` (from the first index, up to but excluding the second), `xs.distinct()`;
- concatenate: `a + b`.

Inside a predicate the other scopes stay visible: `input.samples.filter(s, s.grams >= input.minimumGrams)`. The iteration variable must not be the name of a scope (`input`, `steps`…) or of `math`. A filter always gives a list, also of one item or of none.

## Strings

`s.size()`, `s.startsWith('TEMP-')`, `s.endsWith('@example.org')`, `s.contains('E9')`, `s.matches('^[A-Z]{3}-[0-9]+$')` (a search: anchor with `^` and `$`; the pattern must be a literal, in the portable subset: no lookaround, no flags, no `\b`), `s.lowerAscii()`, `s.upperAscii()`. Join strings with `+`, and convert other values first: `'Total: ' + string(input.total)`. Comparisons of strings are case-sensitive and by code point. `int('42')` and `double('2.5')` parse; `string(x)` writes.

## Numbers and money

`double` is binary floating point: `0.1 + 0.2 == 0.3` is `false`. Money is an integer number of minor units (`totalCents`), so its arithmetic is exact `int` arithmetic; a limit of 500.00 EUR is `50000`. Integer overflow and division by zero are evaluation errors.

## Timestamps and durations

A string in RFC 3339 becomes a timestamp with `timestamp(input.receivedAt)`; durations are written `duration('24h')`, `duration('90s')`, `duration('1h30m')`. Timestamps compare across offsets as instants: `timestamp(a) < timestamp(b)`. Subtracting two timestamps gives a duration: `timestamp(input.receivedAt) - timestamp(input.collectedAt) > duration('24h')`. Add a duration to a timestamp: `timestamp(input.createdAt) + duration('12h')`. There are no accessors for the year, the day of the week or the hour, and no clock.

## Building objects

A map literal with string-literal keys builds an object: `{'vialId': input.vialId, 'volume': steps.measure.output.volume, 'needsTopUp': steps.measure.output.volume < 5}`. In a manifest the same can often be written as a YAML object whose members are whole values, which is simpler. An object cannot be merged with another: write it field by field.

## Unions

A value whose schema is an `anyOf` of objects told apart by a `const` member (the tag) is a union. The tag and the fields common to every variant can be read directly; a field of only some variants must be guarded by a test of the tag first: `steps.scan.output.state == 'error' && steps.scan.output.errorCode.startsWith('W')`, or `p.method == 'card' ? p.last4 : p.iban`. Reading a variant's field without the test is reported before running.

## What the language cannot do

There is no sum and no fold: the total of a list of numbers cannot be computed in an expression. There is no merging of objects, no exact decimal arithmetic, no sorting, no string splitting, joining, replacing or substring, no rounding, no accessors of dates, no `exists_one`, no `dyn`, no `type()`, no loops and no variables of your own. These are not mistakes to work around in the expression: they cannot be written.

## Common traps

- `===`, `!==`, a single `=`, `and`, `or`, `not`: write `==`, `!=`, `&&`, `||`, `!`.
- `?.` and `??`: write `has(x.f) ? x.f : default`.
- `.length`: write `size(x)` or `x.size()`.
- Arrow functions `xs.filter(x => …)`: write `xs.filter(x, …)`.
- `.includes(v)`, `.some`, `.every`, `.find`: write `v in xs`, `exists`, `all`, `filter(…)[0]`.
- `'text' + 3`: convert with `string(3)`.
- `parseInt`, `Number`, `toLowerCase`: write `int()`, `double()`, `lowerAscii()`.
- `x * 2` with a `double` `x`: write `2.0`.
- Reading an optional field without `has()`; comparing it with `null`.
- Backtick template literals: write the text around `${ … }` in the manifest string.

## Idioms

| Need | Expression |
| --- | --- |
| Pass a field on | `input.sampleId` |
| Compare with a threshold | `steps.quote.output.totalCents > 50000` |
| One of several values | `input.matrix in ['blood', 'serum']` |
| Combine conditions | `input.urgent && (input.total > 100 \|\| !input.known)` |
| Optional field with a default | `has(input.note) ? input.note : 'none'` |
| Nullable field with a default | `input.contact != null ? input.contact : 'unknown'` |
| Filter a list | `input.samples.filter(s, s.matrix != 'air')` |
| Project a field | `input.samples.map(s, s.sampleId)` |
| Count matching items | `xs.filter(r, r.ok).size()` |
| Every item | `xs.all(r, r.value <= r.upper)` |
| Largest value | `math.greatest(xs.map(r, r.value))` |
| Sum of a list | not expressible |
| Starts with | `input.code.startsWith('TEMP-')` |
| Elapsed time | `timestamp(input.end) - timestamp(input.start) > duration('24h')` |
| Field of a union variant | `r.status == 'fault' && r.faultCode == 'E1'` |
| New object | `{'id': input.id, 'ok': steps.check.output.ok}` |
