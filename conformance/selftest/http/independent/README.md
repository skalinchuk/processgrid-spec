# Independent expectations for the control API

The files of this directory are request sequences to the [control API](../../../../api/README.md), each in the format of an [`http` case](../../../README.md#http), whose expected responses were written from the contract and the rules alone: [`api/control-api.openapi.yaml`](../../../../api/control-api.openapi.yaml), [`api/README.md`](../../../../api/README.md), [RFC 0009](../../../../rfcs/0009-control-api.md), [RFC 0010](../../../../rfcs/0010-host-rules.md), [Trigger dispatch](../../../../semantics/host/triggers.md), [Version lifecycle and promotion](../../../../semantics/host/lifecycle.md), the chapters they link to, and the case format. They were written and committed before the cases of the suite under [`cases/http/`](../../../cases/http) were read, and then compared with them, so that a case of the suite that agrees with the specification only by repeating its own mistake is found.

They are not part of the suite. Like the other [self-tests](../../../README.md#self-tests), an engine does not run them and a runner does not count them in a result file. Unlike the other self-tests, their content is not synthetic: their manifests are valid manifests and their requests address operations of the contract.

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

## What the sources leave open

Where the sources do not determine a response, the sequence compares no more than they determine, or the point is recorded here with the reading the sequence follows.

1. **A request without `as`.** [conformance/README.md](../../../README.md#http) says that a request without `as` is not authenticated; the description of `as` in [`case.schema.json`](../../../case.schema.json) says that it is authenticated as a principal that may do everything it asks. The two readings give opposite answers to `not-authenticated`, which follows the README. Every other sequence gives `as` for every request except those to `deliverWebhook`, which is not behind the authentication hook.
2. **The pointer of `PGA001` for a version or a channel.** The catalogue names the parameter of the path that names the missing resource, but a version is named by three parameters and a run through a channel by three. `start-run-invalid-input` reads `/path/channel` for a channel the environment does not have. No sequence asks for a version that does not exist.
3. **A move to a version that does not exist.** [H-GATE-3](../../../../semantics/host/lifecycle.md#promotion) gives 409 and `PGV063` at `/body/version`; the response `NotFound` of the contract also covers "something the path or the body names" with 404 and `PGA001`. `move-to-missing-version` follows the rule for moves.
4. **The code of a cursor the host did not give.** [Pagination](../../../../api/README.md#pagination) fixes the status, 400, and the pointer, `/query/cursor`, but no code. `list-versions-forged-cursor` compares the status only.
5. **The state of a run in the answer that starts it.** Whether the run of a process that ends at once is still `running` when `startRun` or an `async` call answers is not fixed. `start-run` and `api-async` admit `running` and `completed`.
6. **The environment that holds a trigger.** An http case gives triggers as manifests, but nothing says which environment holds them ([H-TRIG-1](../../../../semantics/host/triggers.md#rules-no-request-shows) lists the same gap). The trigger sequences give one environment, which they take to hold every trigger of the case.
7. **A rollback with no recorded move.** The case format says that without `channelMoves` no channel can be rolled back, and [H-GATE-5](../../../../semantics/host/lifecycle.md#promotion) gives `PGA008` only when the latest move created the channel. No sequence relies on the answer for a pointer that has no recorded move.
8. **The warning of a deprecated pointer.** A channel may point to a deprecated version, and such a pointer is reported as a warning (`PGV064`), but the body `Channel` of `moveChannel` has no member for diagnostics. No sequence moves a channel to a deprecated version.
9. **A version applied without a package cannot be pinned.** The pin of the process of a run requires `package`, but `applyManifests` admits a process that belongs to no package. The sequences that start runs give their versions a package.
10. **The type of a query parameter.** The request document holds query parameters as text, while `limit` is an integer in the contract. `list-versions-limit-out-of-range` reads the value as the integer it spells, which fails `minimum` and `maximum` (`PGS016`), not `type`.
11. **The order of the checks of a task.** A claim by a principal who is not an assignee, of a task that already has a claimant, breaks two rules (`PGA006` and `PGA005`); which is answered is not fixed. No sequence combines them.
12. **Membership of groups.** Which users belong to a group is the host's knowledge and cannot be given in a case, so the task sequences assign users only.
