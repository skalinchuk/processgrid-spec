# Independent expectations for the control API

The files of this directory are request sequences to the [control API](../../../../api/README.md), each in the format of an [`http` case](../../../README.md#http), whose expected responses were written from the contract and the rules alone: [`api/control-api.openapi.yaml`](../../../../api/control-api.openapi.yaml), [`api/README.md`](../../../../api/README.md), [RFC 0009](../../../../rfcs/0009-control-api.md), [RFC 0010](../../../../rfcs/0010-host-rules.md), [Trigger dispatch](../../../../semantics/host/triggers.md), [Version lifecycle and promotion](../../../../semantics/host/lifecycle.md), the chapters they link to, and the case format. They were written and committed before the cases of the suite under [`cases/http/`](../../../cases/http) were read, and then compared with them, so that a case of the suite that agrees with the specification only by repeating its own mistake is found.

They are not part of the suite. Like the other [self-tests](../../../README.md#self-tests), an engine does not run them and a runner does not count them in a result file. Unlike the other self-tests, their content is not synthetic: their manifests are valid manifests and their requests address operations of the contract. `pgspec api` checks them against the contract as it checks the http cases of the suite, and reports a directory without them.

Every `id` begins with `http-independent-`. The tag `error` marks a sequence whose point is an error response, `success` one whose point is a success; many sequences hold both.

## Sequences

| Sequence | Scenario | Kind |
| --- | --- | --- |
| `api-async` | An async call is answered at once with 202 and the run | success |
| `api-invalid-input` | A call whose body is not of the input type is 422 and starts no run | error |
| `api-sync` | A sync call is answered with the result of the run | success |
| `apply-identical-version` | Applying the same content again changes nothing and keeps the state | success |
| `apply-new-version` | Applying a version the registry does not hold adds it as a draft | success |
| `apply-other-digest` | Other content under an applied version is rejected and nothing is applied | error |
| `apply-schema-violation` | A manifest that violates the schema of its kind is rejected with 422 | error |
| `cancel-running-run` | Cancelling a waiting run records run.cancel-requested as the next event | success |
| `ended-run-refuses-events` | A run that has ended refuses cancellation and signals with 409 PGA003 | error |
| `get-run-completed` | A completed run is read from its history | success |
| `history-page` | The history is paged in the order of sequence numbers | success |
| `idempotency-key-reused` | An idempotency key reused for another body or principal is 422 PGA009 | error |
| `idempotent-replay` | A request repeated with its idempotency key is answered as the first was | success |
| `list-channels-order` | Channels are listed by kind, name and channel, and an unknown environment is 404 | success |
| `list-runs-filtered` | Runs are listed by identifier, and filters apply before paging | success |
| `list-versions-forged-cursor` | A cursor the host did not give is answered 400 | error |
| `list-versions-limit-out-of-range` | A limit outside 1 to 1000 is answered 400 at /query/limit | error |
| `list-versions-order` | Versions are listed by name and then by precedence, not by code points | success |
| `move-created-channel-has-no-rollback` | A channel created by its latest move cannot be rolled back | error |
| `move-evaluation-other-environment` | An evaluation result of another environment does not count | error |
| `move-gates-pass` | A promotion is carried out when every required gate passed for the digest | success |
| `move-later-failure` | A later failure of a gate withdraws an earlier pass | error |
| `move-results-of-other-digest` | Gate results of another version do not count | error |
| `move-to-draft` | Pointing a channel to a draft is 409 PGV063 and the pointer stays | error |
| `move-to-missing-version` | Pointing a channel to a version that does not exist is 409 PGV063 | error |
| `move-verified-unreleased-allowed` | A verified version is promoted where the policy allows unreleased versions | success |
| `move-verified-unreleased-refused` | A verified version is refused where the policy does not allow unreleased versions | error |
| `not-authenticated` | A request without a principal is 401 PGA011 at /headers | error |
| `rollback-to-retired` | A rollback to a retired version is 409 PGV063 at /path/channel | error |
| `rollback-twice` | A second rollback undoes the first | success |
| `start-run` | A run started through a channel pins the version the channel points to | success |
| `start-run-invalid-input` | An input that does not have the input type of the process starts no run | error |
| `task-answer-wrong-form` | An answer that does not have the form type is refused and the task stays open | error |
| `task-claim-by-non-assignee` | A principal that is not an assignee may not claim: 403 PGA006 | error |
| `task-claim-twice` | A task that has a claimant cannot be claimed again, not even by its claimant | error |
| `task-delegate-and-answer` | After a delegation only the new claimant may answer | success |
| `task-delegate-refused` | Delegation to a missing user, by a non-claimant or to a group is refused | error |
| `task-not-open` | Acting on an answered task of a running run is 409 PGA004 | error |
| `task-read-open` | An open task is read from its history, with the form of the pinned process | success |
| `transition-not-in-table` | A transition the lifecycle does not have is 409 PGV061 and the state stays | error |
| `transition-release-breaking` | A breaking release inside the caret range is 409 PGV062; a new major is released | error |
| `transition-retire-pointed-version` | A deprecated version a channel points to cannot be retired | error |
| `transition-retired-is-final` | Every transition from retired is 409 PGV061, and a retired version is still read | error |
| `transition-validate-draft` | A valid draft moves to validated at a principal's request | success |
| `transition-verify-environment-without-policy` | A validated version verifies through an environment to which no policy applies | success |
| `transition-verify-unsatisfied` | Verifying without a satisfied policy in any environment is 409 PGV061 | error |
| `transition-withdraw-deprecation` | A deprecation can be withdrawn and made again | success |
| `trigger-endpoint-wrong-type` | An endpoint of the wrong type, or of a trigger that does not exist, is 404 at /path/trigger | error |
| `validate-changes-nothing` | Validating valid manifests answers 200 and applies nothing | success |
| `validate-unknown-environment` | Validating for an environment the host does not hold is 404 at /body/environment | error |
| `webhook-bad-signature-before-body` | A request that does not verify is 401 whatever its body | error |
| `webhook-header-missing-or-unprefixed` | A missing signature header is 401 at /headers; one without its prefix at the header | error |
| `webhook-invalid-payload` | A verified request whose body is not of the payload type is 422 | error |
| `webhook-secret-without-prefix` | A secret that exists only without the prefix of the store does not verify | error |
| `webhook-signed` | A correctly signed request starts a run, whatever the case of its hexadecimal digits | success |
| `webhook-unsigned-filter` | An unsigned webhook verifies any request; a false filter starts no run | success |

56 sequences, 33 of them errors.

## Comparison with the suite

Each sequence was set beside the cases of the suite that send the same requests, or requests to the same operation in the same situation, and their statuses, header fields and bodies compared. A sequence *agrees* when every response it expects is one the cases expect as well, or is not contradicted by them; it *disagrees* when a case expects otherwise or rests on a state the specification does not allow; it is *not covered* when no case of the suite puts the operation in that situation. A note in an agreeing row names a part of the sequence that no case covers. Every disagreement was a defect of the suite or of the case format, and every one is corrected by the commit the row names. No disagreement was a defect of the contract or of the rules.

| Sequence | Cases of the suite | Verdict | Resolution |
| --- | --- | --- | --- |
| `api-async` | [`call-api-trigger-async`](../../../cases/http/http-call-api-trigger-async.yaml) | agree |  |
| `api-invalid-input` | [`call-api-trigger-input-not-of-its-type`](../../../cases/http/http-call-api-trigger-input-not-of-its-type.yaml) | agree | A member of the wrong type (`PGS002`) is not covered. |
| `api-sync` | [`call-api-trigger-sync`](../../../cases/http/http-call-api-trigger-sync.yaml) | agree |  |
| `apply-identical-version` | [`apply-manifests-identical-version-is-a-no-op`](../../../cases/http/http-apply-manifests-identical-version-is-a-no-op.yaml), [`apply-manifests-same-version-same-digest`](../../../cases/http/http-apply-manifests-same-version-same-digest.yaml) | agree |  |
| `apply-new-version` | [`apply-manifests-enters-the-registry-as-draft`](../../../cases/http/http-apply-manifests-enters-the-registry-as-draft.yaml), [`apply-manifests-new-version-stays-draft`](../../../cases/http/http-apply-manifests-new-version-stays-draft.yaml) | agree |  |
| `apply-other-digest` | [`apply-manifests-other-content-same-version-applies-nothing`](../../../cases/http/http-apply-manifests-other-content-same-version-applies-nothing.yaml), [`apply-manifests-same-version-other-digest`](../../../cases/http/http-apply-manifests-same-version-other-digest.yaml) | agree |  |
| `apply-schema-violation` | [`apply-manifests-manifest-violates-its-schema`](../../../cases/http/http-apply-manifests-manifest-violates-its-schema.yaml) | agree |  |
| `cancel-running-run` | [`cancel-run`](../../../cases/http/http-cancel-run.yaml), [`get-run-does-not-exist`](../../../cases/http/http-get-run-does-not-exist.yaml) | agree |  |
| `ended-run-refuses-events` | [`cancel-run-that-has-ended`](../../../cases/http/http-cancel-run-that-has-ended.yaml), [`signal-run-that-has-ended`](../../../cases/http/http-signal-run-that-has-ended.yaml) | agree |  |
| `get-run-completed` | [`get-run-completed`](../../../cases/http/http-get-run-completed.yaml) | agree |  |
| `history-page` | [`get-run-history`](../../../cases/http/http-get-run-history.yaml), [`get-run-history-page`](../../../cases/http/http-get-run-history-page.yaml) | agree |  |
| `idempotency-key-reused` | [`apply-manifests-idempotency-key-replays-the-answer`](../../../cases/http/http-apply-manifests-idempotency-key-replays-the-answer.yaml) | agree | The same key from another principal is not covered. |
| `idempotent-replay` | [`apply-manifests-idempotency-key-replays-the-answer`](../../../cases/http/http-apply-manifests-idempotency-key-replays-the-answer.yaml) | agree |  |
| `list-channels-order` | [`list-channels-in-order`](../../../cases/http/http-list-channels-in-order.yaml), [`list-channels-unknown-environment`](../../../cases/http/http-list-channels-unknown-environment.yaml) | agree | Channels of agents beside those of processes are not covered. |
| `list-runs-filtered` | [`list-runs-in-order`](../../../cases/http/http-list-runs-in-order.yaml), [`list-runs-filtered-by-state`](../../../cases/http/http-list-runs-filtered-by-state.yaml) | agree |  |
| `list-versions-forged-cursor` | none | not covered | The code of a cursor the host did not give is not fixed (open point 4, an unresolved question of RFC 0009); the sequence expects the status and a diagnostic of severity `error` at `/query/cursor`, by a `schema` matcher that leaves the code open. |
| `list-versions-limit-out-of-range` | [`list-versions-limit-out-of-range`](../../../cases/http/http-list-versions-limit-out-of-range.yaml) | agree | Both read the limit as the integer it spells, which [H-REQ-1](../../../../semantics/host/requests.md#parameters-of-the-query) now requires (open point 10). |
| `list-versions-order` | [`list-versions-in-order`](../../../cases/http/http-list-versions-in-order.yaml), [`list-versions-page-with-a-cursor`](../../../cases/http/http-list-versions-page-with-a-cursor.yaml) | agree | Order by precedence among pre-releases and a version above `1.10` is not covered. |
| `move-created-channel-has-no-rollback` | [`roll-back-channel-without-earlier-version`](../../../cases/http/http-roll-back-channel-without-earlier-version.yaml) | agree |  |
| `move-evaluation-other-environment` | [`move-channel-environment-result-counts-only-there`](../../../cases/http/http-move-channel-environment-result-counts-only-there.yaml), [`move-channel-environment-independent-result-counts-anywhere`](../../../cases/http/http-move-channel-environment-independent-result-counts-anywhere.yaml) | agree |  |
| `move-gates-pass` | [`move-channel-promotes-when-the-gates-pass`](../../../cases/http/http-move-channel-promotes-when-the-gates-pass.yaml), [`move-channel`](../../../cases/http/http-move-channel.yaml) | agree |  |
| `move-later-failure` | [`move-channel-latest-result-counts`](../../../cases/http/http-move-channel-latest-result-counts.yaml), [`move-channel-promotion-refused-when-a-gate-failed`](../../../cases/http/http-move-channel-promotion-refused-when-a-gate-failed.yaml) | agree |  |
| `move-results-of-other-digest` | [`move-channel-result-of-another-digest-does-not-count`](../../../cases/http/http-move-channel-result-of-another-digest-does-not-count.yaml) | agree |  |
| `move-to-draft` | [`move-channel-to-a-draft`](../../../cases/http/http-move-channel-to-a-draft.yaml) | agree |  |
| `move-to-missing-version` | [`move-channel-to-a-missing-version`](../../../cases/http/http-move-channel-to-a-missing-version.yaml) | agree | The case was added when [H-GATE-3](../../../../semantics/host/lifecycle.md#promotion) settled open point 3. |
| `move-verified-unreleased-allowed` | [`move-channel-verified-where-unreleased-allowed`](../../../cases/http/http-move-channel-verified-where-unreleased-allowed.yaml) | agree |  |
| `move-verified-unreleased-refused` | [`move-channel-verified-refused-where-unreleased-not-allowed`](../../../cases/http/http-move-channel-verified-refused-where-unreleased-not-allowed.yaml) | agree |  |
| `not-authenticated` | [`apply-manifests-not-authenticated`](../../../cases/http/http-apply-manifests-not-authenticated.yaml), [`get-version-not-authenticated`](../../../cases/http/http-get-version-not-authenticated.yaml), [`transition-version-not-authenticated-changes-nothing`](../../../cases/http/http-transition-version-not-authenticated-changes-nothing.yaml) | disagree | The cases are right; the description of `as` in `case.schema.json` was wrong and is corrected in a596350 (open point 1). |
| `rollback-to-retired` | [`roll-back-channel-to-a-retired-version-refused`](../../../cases/http/http-roll-back-channel-to-a-retired-version-refused.yaml) | agree |  |
| `rollback-twice` | [`roll-back-channel-twice-returns-to-where-it-started`](../../../cases/http/http-roll-back-channel-twice-returns-to-where-it-started.yaml), [`roll-back-channel`](../../../cases/http/http-roll-back-channel.yaml) | agree |  |
| `start-run` | [`start-run-through-a-channel`](../../../cases/http/http-start-run-through-a-channel.yaml) | agree |  |
| `start-run-invalid-input` | [`start-run-input-not-of-its-type`](../../../cases/http/http-start-run-input-not-of-its-type.yaml), [`start-run-unknown-channel`](../../../cases/http/http-start-run-unknown-channel.yaml) | agree |  |
| `task-answer-wrong-form` | [`answer-task-not-of-its-form`](../../../cases/http/http-answer-task-not-of-its-form.yaml) | agree |  |
| `task-claim-by-non-assignee` | [`claim-task-by-someone-not-assigned`](../../../cases/http/http-claim-task-by-someone-not-assigned.yaml) | agree |  |
| `task-claim-twice` | [`claim-task`](../../../cases/http/http-claim-task.yaml), [`claim-task-with-a-claimant`](../../../cases/http/http-claim-task-with-a-claimant.yaml) | agree |  |
| `task-delegate-and-answer` | [`delegate-task`](../../../cases/http/http-delegate-task.yaml), [`answer-task`](../../../cases/http/http-answer-task.yaml), [`answer-task-by-an-assignee-not-the-claimant`](../../../cases/http/http-answer-task-by-an-assignee-not-the-claimant.yaml) | agree |  |
| `task-delegate-refused` | [`delegate-task-to-an-unknown-principal`](../../../cases/http/http-delegate-task-to-an-unknown-principal.yaml), [`delegate-task-by-someone-not-the-claimant`](../../../cases/http/http-delegate-task-by-someone-not-the-claimant.yaml) | agree | Delegating to a group (`PGS014` at `/body/to`) is not covered. |
| `task-not-open` | [`claim-task-that-is-answered`](../../../cases/http/http-claim-task-that-is-answered.yaml) | disagree | The case claimed an answered task of a run that had ended and expected `PGA004` alone, although `PGA003` applies too. Its run now goes on with a next task: 426a07b. [H-REQ-2](../../../../semantics/host/requests.md#tasks-of-a-run-that-has-ended) has since settled the order, and `claim-task-of-a-run-that-has-ended` expects `PGA003` alone for a task of a run that has ended. |
| `task-read-open` | [`get-task`](../../../cases/http/http-get-task.yaml), [`get-task-does-not-exist`](../../../cases/http/http-get-task-does-not-exist.yaml), [`list-tasks-in-order`](../../../cases/http/http-list-tasks-in-order.yaml) | agree |  |
| `transition-not-in-table` | [`transition-version-not-allowed`](../../../cases/http/http-transition-version-not-allowed.yaml) | agree |  |
| `transition-release-breaking` | [`transition-version-breaking-change-not-released`](../../../cases/http/http-transition-version-breaking-change-not-released.yaml), [`transition-version-releases-a-compatible-version`](../../../cases/http/http-transition-version-releases-a-compatible-version.yaml) | agree |  |
| `transition-retire-pointed-version` | [`transition-version-retire-refused-while-a-channel-points`](../../../cases/http/http-transition-version-retire-refused-while-a-channel-points.yaml) | agree |  |
| `transition-retired-is-final` | [`transition-version-retired-is-final`](../../../cases/http/http-transition-version-retired-is-final.yaml), [`transition-version-retired-version-keeps-its-runs`](../../../cases/http/http-transition-version-retired-version-keeps-its-runs.yaml) | agree |  |
| `transition-validate-draft` | [`transition-version-validates-a-draft`](../../../cases/http/http-transition-version-validates-a-draft.yaml) | agree |  |
| `transition-verify-environment-without-policy` | none | not covered | No case verifies a version for an environment that has no policy, which requires no gate (H-GATE-2); the rule is cited by other cases. |
| `transition-verify-unsatisfied` | [`transition-version-not-verified-without-a-passing-gate`](../../../cases/http/http-transition-version-not-verified-without-a-passing-gate.yaml) | agree |  |
| `transition-withdraw-deprecation` | [`transition-version-deprecates-a-released-version`](../../../cases/http/http-transition-version-deprecates-a-released-version.yaml) | agree | Withdrawing a deprecation, `deprecated` to `released`, is not covered. |
| `trigger-endpoint-wrong-type` | [`call-api-trigger-of-another-type`](../../../cases/http/http-call-api-trigger-of-another-type.yaml), [`deliver-webhook-unknown-trigger`](../../../cases/http/http-deliver-webhook-unknown-trigger.yaml) | agree | A webhook delivery to an `api` trigger is not covered. |
| `validate-changes-nothing` | [`validate-manifests-valid`](../../../cases/http/http-validate-manifests-valid.yaml) | agree |  |
| `validate-unknown-environment` | [`validate-manifests-unknown-environment`](../../../cases/http/http-validate-manifests-unknown-environment.yaml) | agree |  |
| `webhook-bad-signature-before-body` | [`deliver-webhook-wrong-signature`](../../../cases/http/http-deliver-webhook-wrong-signature.yaml), [`deliver-webhook-signature-checked-before-the-body`](../../../cases/http/http-deliver-webhook-signature-checked-before-the-body.yaml) | disagree | The responses agree, but the cases gave the secret to an environment without a secret store, which supplies none. They now name a store, and `PGC014` reports the mistake: cda067e. |
| `webhook-header-missing-or-unprefixed` | [`deliver-webhook-without-signature`](../../../cases/http/http-deliver-webhook-without-signature.yaml), [`deliver-webhook-signature-without-its-prefix`](../../../cases/http/http-deliver-webhook-signature-without-its-prefix.yaml) | disagree | As for `webhook-bad-signature-before-body`: cda067e. |
| `webhook-invalid-payload` | [`deliver-webhook-payload-not-of-its-type`](../../../cases/http/http-deliver-webhook-payload-not-of-its-type.yaml) | agree |  |
| `webhook-secret-without-prefix` | [`deliver-webhook-secret-not-in-the-store`](../../../cases/http/http-deliver-webhook-secret-not-in-the-store.yaml) | agree | Both answer `PGA010`; a store with a prefix, which the secret is looked up under, is not covered. |
| `webhook-signed` | [`deliver-webhook-signed-starts-a-run`](../../../cases/http/http-deliver-webhook-signed-starts-a-run.yaml), [`deliver-webhook-signed-in-upper-case-hex`](../../../cases/http/http-deliver-webhook-signed-in-upper-case-hex.yaml) | disagree | As for `webhook-bad-signature-before-body`: cda067e. |
| `webhook-unsigned-filter` | [`deliver-webhook-filtered-out`](../../../cases/http/http-deliver-webhook-filtered-out.yaml), [`deliver-webhook-starts-a-run`](../../../cases/http/http-deliver-webhook-starts-a-run.yaml) | agree |  |

49 sequences agree, 5 disagree and 2 are not covered. The two that are not covered show no rule that no case cites, and one of them rests on an open point, so neither was added to the suite; `move-to-missing-version`, not covered when the comparison was made, has a case since its open point was settled.

## What the sources leave open

Where the sources do not determine a response, the sequence compares no more than they determine, or the point is recorded here with the reading the sequence follows.

1. **A request without `as`.** [conformance/README.md](../../../README.md#http) says that a request without `as` is not authenticated; the description of `as` in [`case.schema.json`](../../../case.schema.json) said that it is authenticated as a principal that may do everything it asks. The two readings give opposite answers to `not-authenticated`, which follows the README. Settled: the description now says what the README says. Every other sequence gives `as` for every request except those to `deliverWebhook`, which is not behind the authentication hook.
2. **The pointer of `PGA001` for a version or a channel.** The catalogue names the parameter of the path that names the missing resource, but a version is named by three parameters and a run through a channel by three. `start-run-invalid-input` reads `/path/channel` for a channel the environment does not have. No sequence asks for a version that does not exist. Settled by the cases of the suite, which read the [request document](../../../../api/README.md#the-request-document) as the contract does: the pointer is at the most specific value, `/path/version` for a version that does not exist.
3. **A move to a version that does not exist.** [H-GATE-3](../../../../semantics/host/lifecycle.md#promotion) gives 409 and `PGV063` at `/body/version`; the response `NotFound` of the contract also covers "something the path or the body names" with 404 and `PGA001`. `move-to-missing-version` follows the rule for moves. Settled: H-GATE-3 now says that a version that does not exist is answered with `PGV063` too, because the version is a value of the body and not a resource of the path, the reading most consistent with the rule that names every refused move by one code; the case `move-channel-to-a-missing-version` shows it.
4. **The code of a cursor the host did not give.** [Pagination](../../../../api/README.md#pagination) fixes the status, 400, and the pointer, `/query/cursor`, but no code. `list-versions-forged-cursor` compares the status and the pointer, with any code. Open: an unresolved question of [RFC 0009](../../../../rfcs/0009-control-api.md#unresolved-questions), which proposes a code of the area `A`; no case asserts a code.
5. **The state of a run in the answer that starts it.** Whether the run of a process that ends at once is still `running` when `startRun` or an `async` call answers is not fixed. `start-run` and `api-async` admit `running` and `completed`. Open: an unresolved question of [RFC 0009](../../../../rfcs/0009-control-api.md#unresolved-questions), which proposes the state of the history when the answer is written, either one; every case that asserts the state starts a run that waits for a person.
6. **The environment that holds a trigger.** An http case gives triggers as manifests, but nothing said which environment holds them. The trigger sequences give one environment, which they take to hold every trigger of the case, and so does every trigger case of the suite. Settled: [H-TRIG-39](../../../../semantics/host/triggers.md#firing-and-the-run-it-starts) holds a trigger, which names no environment, in every environment of the host, the only reading under which the endpoints the cases call exist; the case `call-api-trigger-held-in-every-environment` calls a trigger in a second environment.
7. **A rollback with no recorded move.** The case format says that without `channelMoves` no channel can be rolled back, and [H-GATE-5](../../../../semantics/host/lifecycle.md#promotion) gives `PGA008` only when the latest move created the channel. No sequence relies on the answer for a pointer that has no recorded move. Open: an unresolved question of [RFC 0010](../../../../rfcs/0010-host-rules.md#unresolved-questions), which proposes `PGA008`, as for a pointer its latest move created; no case rolls back a pointer without a recorded move.
8. **The warning of a deprecated pointer.** A channel may point to a deprecated version, and such a pointer is reported as a warning (`PGV064`), but the body `Channel` of `moveChannel` has no member for diagnostics. No sequence moves a channel to a deprecated version. Open: an unresolved question of [RFC 0009](../../../../rfcs/0009-control-api.md#unresolved-questions), which proposes `diagnostics` in the answer of a move, as in the result of an apply; no case moves a channel to a deprecated version.
9. **A version applied without a package cannot be pinned.** The pin of the process of a run requires `package`, but `applyManifests` admits a process that belongs to no package. The sequences that start runs give their versions a package. Open: an unresolved question of [RFC 0009](../../../../rfcs/0009-control-api.md#unresolved-questions), which proposes a pin without `package` for such a version; no case starts a run of a version without a package.
10. **The type of a query parameter.** The request document holds query parameters as text, while `limit` is an integer in the contract. `list-versions-limit-out-of-range` reads the value as the integer it spells, which fails `minimum` and `maximum` (`PGS016`), not `type`. Settled: [H-REQ-1](../../../../semantics/host/requests.md#parameters-of-the-query) reads the text of a parameter as the type of its schema when it spells a value of it, and as text otherwise, the one reading under which `minimum` and `maximum` of a parameter mean anything; `list-versions-limit-out-of-range` (`PGS016`) and `list-channels-limit-not-a-number` (`PGS002`) cite it.
11. **The order of the checks of a task.** A claim by a principal who is not an assignee, of a task that already has a claimant, breaks two rules (`PGA006` and `PGA005`); which is answered is not fixed. No sequence combines them. Open: an unresolved question of [RFC 0010](../../../../rfcs/0010-host-rules.md#unresolved-questions), which proposes `PGA006` alone; no case combines them.
12. **Membership of groups.** Which users belong to a group is the host's knowledge and cannot be given in a case, so the task sequences assign users only. Open: an unresolved question of [RFC 0010](../../../../rfcs/0010-host-rules.md#unresolved-questions), which proposes members of groups in `given.environments`; no case assigns a task to a group.
13. **The order of `PGA003` and `PGA004`.** Found in the comparison: a task of a run that has ended is not open either, so an action on it breaks two rules, and [Errors](../../../../api/README.md#errors) let a host report either or both. Settled: [H-REQ-2](../../../../semantics/host/requests.md#tasks-of-a-run-that-has-ended), which [the catalogue](../../../../api/README.md#the-catalogue) states, answers such an action with `PGA003` alone; the case `claim-task-of-a-run-that-has-ended` shows a claim and an answer.
