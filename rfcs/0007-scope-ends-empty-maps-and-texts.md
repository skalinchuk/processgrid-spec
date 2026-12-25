# RFC 0007: The end of a branch or an item, the empty map and the type of a text

- Status: accepted
- Authors: Sergii Kalinchuk (@skalinchuk)
- Created: 2026-12-17
- Decided: 2026-12-20
- Supersedes: —
- Superseded by: —

## Summary

Three rules that 0.1.0 left open, or stated twice in different ways, get one reading. A branch of a `parallel` step or an item of a `map` step ends when the interpreter reacts to the event that ends it. A `map` step over an empty list starts no timeout timer. A `title`, `instructions` or a `message` that is one whole value must have a type that a template can embed, and is written as a template writes it. Breaking for engines that read the first two the other way, and for manifests that give a text a value of another type.

## Motivation

**The end of a branch or an item.** Several branches can reach their end in one reaction, and the events of these ends wait in the queue together. 0.1.0 did not say whether a branch whose last event is queued has ended. Take a `parallel` step with `join: first` whose two branches are each one `end` step with an output. When the first end is reacted to, one engine joins with one branch completed and one cancelled, another with two completed. With two failing branches, one engine fails the step with the error of the first, another with that of the last, as the process chapter says.

**The empty map.** [I-ENTER-3](../semantics/interpreter.md#entering-a-step) said that an entry that completes the step at once starts no timer. I-MAP-1 started the timer before it looked at the number of items, and a conformance case expected that timer and its cancellation.

**Texts.** The process chapter said that the `title` and the `instructions` of a `human` step and the `message` of a typed failure "may be a template". A string that is exactly one expression is not a template but a whole value, of any type: `title: ${ input.tags }`, with a list, passed static validation, and no rule said what text the task has. `title: ${ input.rack }`, with an integer, is what an author writes who wants that number as the title, and no rule said how it is written.

## Proposal

### Schemas and profiles

No schema changes what it accepts. The descriptions of the three members name whole values beside templates. The profiles are not changed.

Static validation: [`PGV023`](../docs/validation.md#pgv023) covers the three [texts](../docs/validation.md#text-positions). A text that is a whole value MUST have the type `string`, `int`, `double`, `bool` or a string enumeration, the types of an embedded expression of a template. A list, an object, `null`, a nullable type, a timestamp and a duration are errors.

### Semantics

- [I-STATE-3](../semantics/interpreter.md#the-state-of-a-run): the scope instance of a branch or an item is running until the interpreter reacts to the event that ends it. One that is running when its step ends, or when an enclosing one is cancelled, is cancelled. The new rule [I-SCOPE-3](../semantics/interpreter.md#the-end-of-a-scope-instance) says that the end of a step in a scope instance that is not running cancels the timers of that step and leads to nothing else; a state that it recorded still holds. The joins count every branch or item as exactly one of completed, failed and cancelled.
- [I-MAP-1](../semantics/steps/map.md): the timer is started only when the list has an item.
- [I-DECIDE-8](../semantics/interpreter.md#the-contract): a text that is a number or a boolean is written exactly as a template writes it.

### Conformance

One existing case changes its expected result: `decide-map-over-an-empty-list-completes-at-once` no longer expects the timer and its cancellation. New cases:

- the ends of branches and items: among others `decide-parallel-first-every-branch-completes-in-the-entry`, `decide-parallel-first-every-branch-fails-in-the-entry` and `decide-map-item-fails-while-a-completion-is-queued`;
- texts: `validation-expression-title-a-list`, `validation-expression-failure-message-a-nullable-string`, `validation-expression-texts-of-numbers-valid`, `decide-human-title-that-is-a-number` and `decide-end-failure-with-a-message-that-is-a-double`.

### Examples

Valid, with `input.rack` an integer: the title of the task for rack 12 is `12`.

```yaml
title: ${ input.rack }
```

Invalid, with `input.tags` a list of strings: `PGV023` at the `title`.

```yaml
title: ${ input.tags }
```

## Compatibility

**Breaking for manifests.** A manifest whose `title`, `instructions` or `message` is a whole value of another type was valid and is now `PGV023`. Its author selects a field, converts a timestamp or a duration with `string(…)`, or gives a nullable value a default: `${ input.remark == null ? 'none' : input.remark }`.

**Breaking for engines.** An engine that counted a branch or an item as ended when its last event was emitted returns other commands when several end in one reaction: it enters steps in a branch that has been cancelled, joins with other counts, or fails with another error. An engine that started the timer of an empty map emits two commands more. A run recorded by such an engine can continue, because between two calls no event is queued and the state is the same in both readings.

## Alternatives

- **A branch ends when its last event is emitted.** The join would then see ends that no rule has handled yet: with `first`, the winner would be joined beside others that count as completed too. Ending with the reaction follows the order of the history.
- **Start the timer of an empty map, and cancel it.** Both events say nothing about the run, and I-ENTER-3 would need an exception for one kind.
- **Allow only strings as texts.** An author would have to write `string(…)` around a number that a template accepts as it is.
- **Write every other value as JSON text**, as for the variables of a prompt. JSON in the title of a task is nearly always a mistake, and the mistake is certain before the run, so it is better reported there.
- **Doing nothing.** Two conforming engines would give different histories for the same events.

## Security and privacy

A list or an object, which can hold more data than its author had in mind, can no longer be shown to the assignees of a task or returned in a message as a whole. Otherwise none.

## Unresolved questions

None.

## Decision

—
