# Canaries and shadow runs

How a host divides the runs started through a channel between the version the channel points to and a **canary**, how it promotes or aborts a canary from the runs it had, and how it runs a **shadow** version on the inputs of live runs without letting it act on the world. A channel, its pointers and how a run started through it pins its version are defined in [Channels](../../docs/versioning.md#channels) and in [the environment](../../docs/manifests/environment.md#channels); moves, gates and their results in [Version lifecycle and promotion](lifecycle.md); the canary analysis of a policy in [Policy](../../docs/manifests/policy.md#canary-analysis); how a suite is run and scored in [Evaluation](evaluation.md). This chapter says what a host does with a canary and a shadow.

This chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The rules were proposed in [RFC 0012](../../rfcs/0012-canary-and-shadow.md). Every rule binds a host; [H-ROLL-12](#suppressed-effects) binds the interpreter of its engine as well. [http cases](../../conformance/README.md#http) cite the rules of the channel, of assignment and of starting a shadow run, [eval cases](../../conformance/README.md#eval) the rules of the analysis, and [decide cases](../../conformance/README.md#decide) the suppression of effects; [Which cases show a rule](#which-cases-show-a-rule) gives the types of the cases that can show each rule, and a citation by a case of another type does not count.

## Contents

- [The canary and the shadow of a channel](#the-canary-and-the-shadow-of-a-channel)
- [Assignment](#assignment)
- [Analysis of a canary](#analysis-of-a-canary)
- [Promotion and abort](#promotion-and-abort)
- [Shadow runs](#shadow-runs)
- [Suppressed effects](#suppressed-effects)
- [Which cases show a rule](#which-cases-show-a-rule)
- [Rules no case shows](#rules-no-case-shows)

## The canary and the shadow of a channel

A channel of an environment points to one version, **its version**. It MAY in addition have a **canary**, a second version with a percentage of the runs started through the channel, and a **shadow**, a third version that runs beside every run started through the channel without acting on the world ([Channels](../../docs/manifests/environment.md#channels)). The version, the canary version and the shadow version of a channel are three **pointers** of the channel.

**H-ROLL-1. Set and removed by moves.** A host MUST set, change and remove the canary and the shadow of a channel only by a move: by `moveChannel`, which gives the channel the canary and the shadow of its request and removes the ones the request leaves out; by an apply of an `Environment` manifest that gives the channel another canary or shadow than it has, or none where it has one; and by a promotion or an abort ([H-ROLL-8](#promotion-and-abort), [H-ROLL-9](#promotion-and-abort)). A pointer of a channel moves, in the sense of [H-GATE-6](lifecycle.md#promotion), when a move gives it another version than it had or a version where it had none, and the host MUST check the conditions of [H-GATE-3](lifecycle.md#promotion) for the canary version and the shadow version that a move moves as for the version, at that time and at no other, with one difference, the **admission** of a version to limited traffic: a canary version whose percentage after the move is greater than 0 and less than 100, and a shadow version, satisfy the policy of the environment when the result that counts for every gate the policy requires other than `drift` exists and passes ([H-GATE-2](lifecycle.md#gate-results)). The `drift` gate reads the live runs of the version in the environment ([The gates](../../docs/manifests/policy.md#the-gates)), which a version has only once a canary of it has taken runs, and a shadow run is never one ([H-ROLL-11](#shadow-runs)); so it is not checked when a version is admitted, and it is checked, with every other gate, for every move that makes a version the version of a channel — by `moveChannel`, by a rollback, by an apply and by a promotion ([H-ROLL-8](#promotion-and-abort)) — and for a canary version at 0 % or 100 %. A version therefore reaches a channel of an environment whose policy has a drift gate through a canary, and the runs assigned to that canary are the runs its drift gate reads. A pointer that does not meet them MUST be rejected as H-GATE-3 rejects a version, with `PGV063` at the pointer — `/body/canary/version` or `/body/shadow` of a `moveChannel`, or the `canary/version` or the `shadow` of the pointer of the channel in an applied manifest — and the channel then keeps all its pointers. Removing a canary or a shadow, and changing only the percentage of a canary, move no pointer and check nothing, except a change of only the percentage to 100 from less than 100: it checks the canary version as a canary set at 100 % is checked, every gate, `drift` among them, and is rejected at the version of the canary as a move of it is. A rollback ([H-GATE-5](lifecycle.md#promotion)) moves the version of the channel back to the version the latest move of its version moved it from, and removes the canary and the shadow of the channel; a move that changed only the canary or the shadow is not the latest move it reads.

**H-ROLL-2. What a channel points to.** A version that is the canary version or the shadow version of a channel is a version that the channel points to for [H-LIFE-10](lifecycle.md#transitions): the host MUST NOT retire it while the channel has it. Everywhere else the version a channel points to is its version: the `version` of the channel in the control API, the baseline of a suite ([H-EVAL-11](evaluation.md#baseline)) and the version a run started through a channel without a canary runs.

## Assignment

**H-ROLL-3. The bucket of a run.** The **bucket** of a run is a whole number from 0 to 9999 computed from the identifier of the run alone: the first eight bytes of the SHA-256 hash of the identifier written in UTF-8, read as an unsigned integer with the most significant byte first, modulo 10 000. A host MUST compute it so, and nothing else — not the input, the time, the principal or the host — takes part in it.

**H-ROLL-4. Assignment.** When a run is started through a channel that has a canary — by `startRun`, by a trigger, or in any other way a run is started through a channel — the host MUST give the run its identifier first, and MUST then start it with the canary version when the bucket of the run is less than the percentage of the canary times 100, and with the version of the channel otherwise: at 0 % no run starts with the canary version, and at 100 % every run does. The run pins the version so chosen as any run started through a channel pins its version ([Channels](../../docs/versioning.md#channels)), keeps it to its end ([H-LIFE-12](lifecycle.md#runs-keep-their-versions)), and is **assigned to the canary** when it was started with the canary version. A run that cannot be started because its input does not have the input type of the version it was assigned to is not started, as for any run; the host does not try the other version.

The test vectors below give, for thirteen identifiers, the first eight bytes of the hash in hexadecimal, the integer they are read as, the bucket, and the pointer each run starts with at five percentages. A bucket exactly at the percentage times 100, such as 500 at 5 % or 5000 at 50 %, is not less than it, and starts the version of the channel. The tests of the tools of this repository compute the table again from the identifiers.

<!-- assignment-vectors -->
| Run | First eight bytes | Integer | Bucket | 0 % | 5 % | 25 % | 50 % | 100 % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `run-003617` | `988f3ed4d93e55c0` | 10993074299333400000 | 0 | version | canary | canary | canary | canary |
| `run-003026` | `40c69ed1e547f6f1` | 4667592688148150001 | 1 | version | canary | canary | canary | canary |
| `run-002949` | `169f129c61bfdb44` | 1630042052995570500 | 500 | version | version | canary | canary | canary |
| `run-000012` | `8b11263a9fcfad27` | 10020832679107210535 | 535 | version | version | canary | canary | canary |
| `run-001846` | `c76223ea3fcfe654` | 14367085250265212500 | 2500 | version | version | version | canary | canary |
| `run-000010` | `1e8ff7a132d73992` | 2202251014522222994 | 2994 | version | version | version | canary | canary |
| `run-000005` | `cf60979ae874d149` | 14943110255196033353 | 3353 | version | version | version | canary | canary |
| `run-000004` | `0c56e6b055d47fcc` | 889151621480873932 | 3932 | version | version | version | canary | canary |
| `run-003743` | `1df3ae89e21823e7` | 2158260553667584999 | 4999 | version | version | version | canary | canary |
| `run-003551` | `7a0ab02614ef1b58` | 8794034900000775000 | 5000 | version | version | version | version | canary |
| `run-000001` | `852252b6f041022a` | 9593321101920895530 | 5530 | version | version | version | version | canary |
| `run-000002` | `26a0036acdd92f27` | 2783228326969945895 | 5895 | version | version | version | version | canary |
| `run-025350` | `f50c967fce55455f` | 17657653714679579999 | 9999 | version | version | version | version | canary |
## Analysis of a canary

The **analysis** of a canary is defined by the `canary` member of the policy that applies to the environment ([Canary analysis](../../docs/manifests/policy.md#canary-analysis)): its `suites`, its `window`, its `minRuns`, 1 when it is not given, and its `maxErrorRate`.

**H-ROLL-5. Windows.** When the policy that applies to an environment has a canary analysis, the host MUST analyse the canary of every channel of the environment in **windows**. The first window begins at the later of two instants: when the move that gave the channel its canary, or changed its canary version or its percentage, was carried out; and when the canary analysis came into force for the environment — a policy with a `canary` member came to apply to it, or the policy that applies to it was applied with a `canary` member where it had none. Every window lasts the `window` of the analysis in force when the window begins, is analysed by that analysis — its `suites`, its `minRuns` and its `maxErrorRate` — and is followed at once by the next. A change of the analysis in force — an apply of the policy that changes or removes its `canary` member, or a change of the policy that applies to the environment — ends the window that has not ended, and that window is not analysed; the next window begins at the change when an analysis is in force after it, and otherwise none begins until one comes into force again, and the first window then begins when it does. A window is therefore analysed under the analysis that was in force when it began. The host MUST analyse a window when it ends, and at no other time. The **runs of the window** are the runs assigned to that canary through that channel whose final event is `run.completed` or `run.failed` and has a `time` at or after the start of the window and before its end; a run that has not ended when a window ends belongs to the window in which it ends, and a run that was cancelled belongs to none. A move that changes or removes the canary ends its windows, and the window that has not ended is not analysed. Without a canary analysis in the policy, or without a policy, the host MUST NOT analyse a canary: it stays until a move changes it.

**H-ROLL-6. The score records of a window.** For a window that has at least one run, the host MUST run every suite of the analysis's `suites` whose target names the process or the agent of the channel and whose range admits the canary version, by the [rules of evaluation](evaluation.md), with these differences: the candidate is the canary version; the records of the dataset are the runs of the window, in ascending order of the `time` of their final events and then of their identifiers, each with the identifier of the run as `id`, the input of the run as `input` and no `expected`; and the observation of each record is that of its run, built from its history by [H-EVAL-2](evaluation.md#running-a-suite), in place of the run that [H-EVAL-1](evaluation.md#running-a-suite) would start. A suite with a `baseline` has the baseline of [H-EVAL-11](evaluation.md#baseline): for a suite whose baseline channel is the channel of the canary, the version of the channel. The host MUST keep the score record of each such run of a suite ([H-EVAL-14](evaluation.md#the-verdict-and-the-score-record)) against the digest of the canary version, apart from the score records of evaluation: a score record of a window is never the baseline of a later run and never a result of a gate.

**H-ROLL-7. The verdict of a window.** The analysis of a window decides one **verdict**, and the host MUST decide it so:

- `wait` when the number of runs of the window is less than `minRuns`: the canary stays, and the next window decides;
- otherwise `promote` when at least one suite was run for the window, every suite run for it passed ([H-EVAL-13](evaluation.md#the-verdict-and-the-score-record)), and the number of the runs of the window that failed is less than or equal to `maxErrorRate` times the number of its runs;
- otherwise `abort`.

Every comparison is exact, as in [H-EVAL-6](evaluation.md#scores). A value exactly at its threshold does not stop a promotion: a window with exactly `minRuns` runs decides; a metric whose score is exactly its threshold passes ([H-EVAL-8](evaluation.md#scores)); a metric that falls below its baseline by exactly `maxRegression` does not regress ([H-EVAL-12](evaluation.md#baseline)); and a window in which exactly `maxErrorRate` times its runs failed is promoted. A canary that no suite of the analysis targets is never promoted.

## Promotion and abort

**H-ROLL-8. Promotion.** On the verdict `promote`, the host MUST move the channel: its version to the canary version, and its canary removed; its shadow stays. A promotion is a move ([H-GATE-6](lifecycle.md#promotion)), recorded as one ([H-GATE-4](lifecycle.md#promotion)) with the window and its verdict as its reason and with no principal, and the host MUST check the conditions of [H-GATE-3](lifecycle.md#promotion) for the canary version when it makes it. When they do not hold, the host MUST NOT make the promotion: the channel keeps its version and its canary, and the host analyses no later window of that canary until a move changes it.

**H-ROLL-9. Abort.** On the verdict `abort`, the host MUST remove the canary of the channel and change nothing else of it. An abort is a move that moves no pointer, recorded as one ([H-GATE-4](lifecycle.md#promotion)) with the window and its verdict as its reason and with no principal, and checks nothing. Runs that were assigned to the canary keep their version to their end ([H-LIFE-12](lifecycle.md#runs-keep-their-versions)).

## Shadow runs

**H-ROLL-10. Starting a shadow run.** When a run is started through a channel that has a shadow — the **live run** — the host MUST, once it has created the live run, create a **shadow run**: a run of the shadow version in the same environment, with the input of the live run, its references resolved as for any run ([I-RUN-1](../interpreter.md#run-start)), whose `run.started` has the `trigger` of the live run and the member `shadow` with the identifier of the live run. The identifier of the shadow run is the host's choice ([E-ID-1](../events.md#identifiers)). When the input does not have the input type of the shadow version, or the shadow run cannot be created for another reason, the host creates no shadow run, and the live run is not affected. A shadow run is not a run started through a channel: it is assigned to no canary, has no shadow of its own and is a run of no window.

**H-ROLL-11. Nothing of a shadow run reaches the caller or a pointer.** A host MUST answer every request, call and delivery that starts a live run as if the channel had no shadow: the run it answers with, the output of a synchronous call, the events of a stream and the callback of an asynchronous call are those of the live run, and a failure of the shadow run changes none of them. A host MUST NOT let a shadow run move a pointer or count towards a gate: it is not a run of a window ([H-ROLL-5](#analysis-of-a-canary)), not a run of a `drift` gate, and gives no gate result; and no event of its history, nor of the history of a child it starts, fires a [`state` trigger](triggers.md#state) ([H-TRIG-35](triggers.md#state)). The host holds a shadow run as any other run: it can be read, listed and cancelled through the control API.

## Suppressed effects

An effect is **kept** in a shadow run when its action, the part of its name after the last `.`, is `read` — `network.read`, `filesystem.read`, `database.read`, or an effect of a package such as `lab-instruments/balance.read` — or when it is `model.invoke`. Every other effect is **suppressed** in a shadow run, and so is everything that asks a person: a human task and an approval.

**H-ROLL-12. Suppression.** In a shadow run — a run whose `run.started` has `shadow` — the interpreter MUST NOT deliver an invocation of a skill that declares a suppressed effect, create a task or request an approval. Where its rules would, it MUST emit instead, with the error `{"type": "effect-suppressed", "payload": {"effects": e}}`, where *e* lists in ascending code-point order the suppressed effects the skill declares, or, for a call whose effects are all kept but that would need an approval, the effects the approval would be asked for:

- for a `skill` step whose pinned skill declares a suppressed effect, at its entry ([I-SKILL-1](../steps/skill.md#entry)): `schedule-step` for attempt 1 with the kind `skill`, `uses` and the `input`, without `invocation`, then `fail-step` for attempt 1 with the error. No timeout timer is started ([I-ENTER-3](../interpreter.md#entering-a-step)), and the failure is never retried, because nothing was delivered ([I-RETRY-2](../interpreter.md#retry)); the step's `onError` decides as for any failure ([I-ERROR-1](../interpreter.md#failure-and-onerror));
- for a tool call of an agent whose skill declares a suppressed effect or that would need an approval, after the checks of [I-AGENT-4](../steps/agent.md) for a tool the agent may not call and for arguments that are not valid: `reject-tool-call` with the error, which the model receives as the result of the call;
- for a guardrail whose skill declares a suppressed effect or that would need an approval ([I-AGENT-14](../steps/agent.md)): `fail-step` for attempt 1 with the error, because a guardrail that cannot run is never skipped. For the first input guardrail, which [I-AGENT-1](../steps/agent.md) calls at the entry, the entry then fails the step and starts no timeout timer;
- for a `human` step, in place of the entry that [I-HUMAN-1](../steps/human.md) gives when it would create the task: `schedule-step` for attempt 1 with the kind `human`, then `fail-step` for attempt 1 with an error of type `effect-suppressed` without `payload`, and no timer.

A skill whose effects are all kept, or that declares none, is invoked as in any other run, and so is every model call. The history of a shadow run therefore records, for every call it suppressed, the pinned skill and the input or the arguments the call would have had, and the effects it would have had in the error, and records that nothing was delivered for it.

**H-ROLL-13. The child of a shadow run.** A child run that a shadow run starts is a shadow run: when an engine applies `start-subprocess` in a shadow run, it MUST give the `run.started` of the child the `shadow` of the parent ([C-APPLY-9](../commands.md#child-runs)).

## Which cases show a rule

Cases of three types show the rules of this chapter, and each type shows only some of them: an http case what a host answers about a channel and the runs started through it, an eval case the score record and the verdict of one window, and a decide case the commands of the interpreter in a shadow run. The table below gives, for every rule, the types of the cases that can show it. A case that cites a rule its type cannot show is a mistake: the coverage report does not count the citation, and `pgspec generate` and `pgspec evals` report it.

<!-- citing-types -->
| Rule | Cases |
| --- | --- |
| `H-ROLL-1` | http |
| `H-ROLL-2` | http, eval |
| `H-ROLL-3` | http |
| `H-ROLL-4` | http |
| `H-ROLL-5` | eval |
| `H-ROLL-6` | eval |
| `H-ROLL-7` | eval |
| `H-ROLL-8` | http |
| `H-ROLL-9` | http |
| `H-ROLL-10` | http |
| `H-ROLL-11` | http |
| `H-ROLL-12` | decide |
| `H-ROLL-13` | decide |

## Rules no case shows

The cases give the state a host holds and expect what it answers, the score record and the verdict of one analysis, or the commands of an interpreter; none has a clock, and none lets a host act of its own accord. The rules below are about what lies outside that, and are listed with the reason; every other rule of this chapter is cited by an http, an eval or a decide case.

<!-- engine-tested -->
| Rule | Why no case shows it |
| --- | --- |
| `H-ROLL-5` | An eval case gives the runs of one window; when a window begins and ends, and which runs fall into it, depends on the clock of the host and on when the canary analysis of the policy was enabled, changed or removed, neither of which a case gives. |
| `H-ROLL-8` | A promotion is a move that the host makes of its own accord at the end of a window; no request makes it, and no case has the clock that ends the window. |
| `H-ROLL-9` | An abort is a move that the host makes of its own accord at the end of a window, as for `H-ROLL-8`. |
| `H-ROLL-13` | The engine, not the interpreter, writes the `run.started` of a child run, so no decide case shows it; and no request of an http case can name the child of a shadow run, whose identifier and whose parent's the host chooses. |
