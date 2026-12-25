# Runner of the authoring benchmark

The runner gives every task of the authoring benchmark to every configured model in every configured expression language, checks each answer with the reference checker (or, for the CEL arm, with the engine of its [`processgrid` backend](../README.md#the-processgrid-backend)), returns the checker's diagnostics to the model for up to three correction rounds, records every call, and computes the numbers the benchmark reports. It is its own uv project; the package is `authoring_runner` and the command `authoring-run`.

## Commands

Run from this directory, or pass `--project benchmarks/authoring/runner` to `uv run`:

```sh
uv run authoring-run config --config ../config.example.yaml      # what is still missing
uv run authoring-run run --config my-config.yaml --results ../results/<run-name> [--backend processgrid]
uv run authoring-run rescore --results ../results/<run-name> --bench .. [--backend B]
uv run authoring-run rescore --results ../results/<run-name> --bench .. --check
uv run authoring-run compare --results ../results/<run-name> --bench .. --backend processgrid --output FILE
uv run authoring-run taxonomy --results ../results/<run-name>
uv run authoring-spend status --results ../results/<run-name>
uv run authoring-spend reconcile --results ../results/<run-name> --reservation N --usd X --reason "..."
```

- `config` checks a configuration and lists the placeholders and missing prices that keep it from a measured run. Exit 0 when it is ready, 1 when it is not.
- `run` runs the benchmark, or continues the run already recorded in `--results`. `--bench` is the benchmark directory (the one with `preamble.md`, `guides/` and `tasks/`); it defaults to the directory of the configuration file. `--task ID` (repeatable) runs only the named tasks. Exit 0 when every cell completed, 1 when the spend cap, a failed call or an [undecided answer](#undecided-answers) stopped the run, 2 on a usage or configuration error.
- `run --backend` names what checks the answers: `reference` (the default) or `processgrid`, which checks the CEL arm with the engine and the other arms with the reference checker. The run records it in `provenance.json`. Before it records anything or calls any model, `run` makes sure the checker can check answers on this checkout: the reference checker is installed and, for `processgrid`, the wheel the lock names is present with the SHA-256 the lock pins, the engine starts and the version it reports is the pinned one. Otherwise it exits 2 naming the cause, and nothing is paid for.
- `rescore` recomputes every number of a recorded run from its recordings, without calling any model, and writes `rescore.json` (or `--output`) beside `scores.json`. It checks with the backend the run's `provenance.json` records (the reference checker when it records none), or with `--backend`. With `--check` it writes nothing and exits 1 unless the recomputed numbers are exactly the recorded `scores.json`, byte for byte; it re-scores only with the checker that measured the run, the same engine included, and exits 2 when asked for another.
- `compare` checks every recorded answer of the cells in the languages a backend serves again with that backend, scores those cells as `rescore` does, and writes to `--output` the verdict of each cell beside the recorded one (`solved_first`, `solved`, `rounds_used`), with the verdict and the diagnostic codes of every round of a cell that differs. It records what checked the answers, with the engine's revision for the `processgrid` backend: the version and the SHA-256 of its wheel, which the pin gives, and `revision`, the revision of its sources when the running engine reports one in its `describe` (`null` when it reports none). Before checking anything it makes sure the backend can be used, as `run` does, and exits 2 otherwise. It changes nothing in the run. It prints every cell that differs and the counts, and exits 1 when the run has no cell in those languages or its files cannot be read. A verdict is compared only with a real recorded one: before it checks anything or writes any file, it requires the `cells` of the run's `scores.json` to be a non-empty table with exactly one row for each cell it compares, each row a cell of the run's plan given once, with `solved_first` and `solved` booleans and `rounds_used` a count of rounds; otherwise it exits 1 naming the row or the cell. A cell with an [undecided answer](#undecided-answers), left so by the run or by the backend now, is marked `undecided` and counted apart, neither the same nor different; the comparison is written and the command exits 1.
- `taxonomy` counts the diagnostics a run recorded, by kind, and writes the tables as Markdown: every diagnostic and those of first attempts, first attempts with a diagnostic inside an expression, the cells fixed in a correction round, and the kinds in the last round of every unsolved cell. A YAML file that cannot be read is told apart by the line it fails on: `: ` inside an unquoted expression, `: ` in the text of an unquoted template, or another cause. `PGB007`, a check the checker could not decide because its engine did not answer in time, is a kind of its own, not a mistake of the model's. It reads only the recordings and calls no checker, so it counts the verdicts of the checker that measured the run. Every count of failures in a run's report comes from it.

- `authoring-spend status` shows what a run and the runs beside it count as spent, and its open reservations; `authoring-spend reconcile` replaces an open reservation with the amount the vendor's bill shows, with the reason recorded. See [Tokens, cost and the spend cap](#tokens-cost-and-the-spend-cap).

`run`, `rescore` and `compare` call `check_solution` of the reference checker (package `authoring_checker`), which must be installed in the runner's environment, with the backend of the run; the `processgrid` backend also needs the engine's wheel ([The pin](../README.md#the-pin)). Tests inject a stand-in instead.

## Configuration

[`config.example.yaml`](../config.example.yaml) is the template: three vendors, a frontier and a small model each, a budget of US$150 for every run. Copy it and replace the placeholders.

| Key | Meaning |
| --- | --- |
| `spend_cap_usd` | The budget, in US dollars, of every run recorded beside this one: the runs in the directories that share the parent of `--results`, this one included. The run refuses any HTTP attempt that could take their spend together above it. |
| `languages` | The arms of the benchmark: `cel`, `jsonata`, `jmespath`. |
| `correction_rounds` | Correction rounds after the first attempt (default 3). |
| `task_set` | The [revision of the task set](../README.md#revisions-of-the-task-set) the run measures, a number from 1 (default 1, the task set under `tasks/`). It is recorded in `run.json`; `rescore` and `compare` check the answers with the tasks of that revision, and a run is continued only with the revision it started with. |
| `timeout_s` | Seconds to wait for one response. |
| `retry` | `attempts`, `initial_delay_s`, `max_delay_s` for transient errors. |
| `models[].name` | Label of the model in the results: lower case, unique. |
| `models[].provider` | `anthropic`, `openai`, `google`, or `fake` for the scripted model. |
| `models[].model` | The identifier pinned at the vendor. A value in angle brackets is a placeholder. |
| `models[].tier` | `frontier` or `small`. The decision rule averages over the frontier models. |
| `models[].key_env` | The environment variable that holds the key. The key itself is never in a file. |
| `models[].price` | `input_per_million` and `output_per_million`, in US dollars. |
| `models[].max_output_tokens` | The output limit sent with each call (default 8192); also the output the reservation of every attempt assumes. |
| `models[].base_url` | Optional: another endpoint of the same API. |
| `models[].params` | Optional: more fields of the vendor's request body, such as `temperature` or a reasoning setting; for Google, `generationConfig` is merged with the output limit. |
| `models[].script` | For `fake` only: the script of answers, relative to the configuration file. |

Adding a model is adding an entry. The run refuses a configuration that still holds a placeholder or lacks a price. Every number must be finite: the cap and `timeout_s` positive, the prices and the retry delays not negative, `max_output_tokens` between 1 and 1,000,000. YAML reads `.nan` and `.inf` as numbers, and a NaN would make every comparison with the cap false, so the configuration is refused before any model is built.

## Prompt and answers

The first message of a task is the preamble, the guide of the language, the task's `prompt.md`, the list of files to return and the starting files, each as a fenced block whose info string carries `path=<path>` — the same format the model answers in. Only the guide differs between the languages of one task. Everything goes in one user message, with no system prompt, so the three vendors get the same text.

From an answer the runner takes every fenced block (backticks or tildes, three or more) whose info string has `path=<path>`, with the path in plain form or quoted. Anything outside such blocks is ignored. A path that is absolute or contains `..` is not a file; a block without a path or never closed is not one either; these are listed in the recording under `extraction.ignored`. When a path occurs twice the later block wins. The checker receives the extracted files and adds the starting files for the paths the answer does not contain; a missing output is its validity failure.

When an answer does not solve the task, the next message is a fixed sentence and the checker's `diagnostics`, exactly, as JSON. The conversation so far is sent again with it. A cell ends when an answer solves the task or after the first attempt and `correction_rounds` corrections. A task a language cannot express (`inexpressible`) is not sent and counts as not solved.

### Undecided answers

An answer is recorded, in its round file with the status `unscored`, as soon as its response arrives and before the checker sees it. When the checker cannot decide it (a diagnostic [`PGB007`](../checker/README.md#codes): its engine did not answer in time), the round is recorded with the status `undecided` and the checker's result, the run makes no further call and stops with the status `suspended` (exit 1), and the run is incomplete. An undecided answer is no verdict: it is not a failed attempt, it lowers no share, it is not shown to the model as diagnostics and it buys no correction round; it counts in no number (no attempt, tokens or cost of its cell's scores; its cost stays in the spend ledger). Continuing the run (the same `run` command) first checks again every recorded answer without a verdict, before any model is called: decided, the round becomes a completed round and the run goes on; still undecided, the run stops again without a call. A checker that fails on an answer (an engine that stops, say) stops the run in the same way, with the status `error` (exit 1): the round stays `unscored`, with the error under `scorer_error`, and the continued run checks the stored answer before any call instead of buying it again. `rescore` and `rescore --check` give no numbers when the checker cannot decide a recorded answer: they name the rounds and exit 1. `taxonomy` counts only completed rounds.

## The adapters

Each adapter is written against the vendor's HTTP API with the standard library, without a vendor SDK:

| Provider | Endpoint | Key header | Output limit | Input tokens | Output tokens |
| --- | --- | --- | --- | --- | --- |
| `anthropic` | `POST /v1/messages` | `x-api-key` | `max_tokens` | `input_tokens` plus cache creation and cache reads | `output_tokens` |
| `openai` | `POST /v1/chat/completions` | `authorization: Bearer` | `max_completion_tokens` | `prompt_tokens` | `completion_tokens` (reasoning included) |
| `google` | `POST /v1beta/models/<model>:generateContent` | `x-goog-api-key` | `generationConfig.maxOutputTokens` | `promptTokenCount` | `candidatesTokenCount` plus `thoughtsTokenCount` |

The answer is the text of the response; Anthropic's non-text blocks and Google's thought parts are left out. HTTP statuses 408, 409, 425, 429, 500, 502, 503, 504 and 529, and a request that got no response, are retried with exponential back-off (`initial_delay_s`, doubled each time, at most `max_delay_s`, or the `Retry-After` the vendor sent). Any other status, a response that cannot be read, or retries that ran out end the call as failed: the run records it and stops with exit 1. Running the same command again continues it.

## Tokens, cost and the spend cap

The tokens of a call are those the vendor reports as billed; the cost is the tokens times the configured prices.

**One budget for every run.** `spend_cap_usd` is not the budget of one run: it is the budget of every run recorded under the same parent directory as `--results`. Before it starts, the runner adds up what each of them spent: each directory beside the results directory that holds a run's files (`run.json` or `spend.jsonl`) counts with the total of its ledger, or, for a run recorded before the ledger existed, with the larger of the `spent_usd` of its `run.json` and the sum of the `cost_usd` of its recorded rounds. Other directories are ignored; a run whose spend cannot be read stops the new run before anything is sent. So runs of one budget are kept under one directory (the committed runs are under `../results/`), the cap of each is the whole budget, and nothing is deducted by hand. Runs that share a budget are run one after another, not at the same time: a run reads the spend of the others when it starts.

**A reservation before every attempt.** A vendor can bill an attempt whose reply never arrives, and the transport retries. So before every HTTP attempt, each retry included, the runner reserves the most the attempt can cost and appends the reservation to the ledger `spend.jsonl` in the results directory, flushed and synced to disk, before the request is sent. The attempt is refused unless the spend of the other runs, the spend of this run, its open reservations and the new reservation together stay within `spend_cap_usd`. The reservation is the configured prices times:

- input: every byte of the request body as one token, plus 64 per request and 16 per message. Every token of a vendor's tokeniser stands for at least one byte of UTF-8 text (byte-level BPE tokens are byte sequences; SentencePiece falls back to single bytes), and JSON encoding never makes a string shorter, so the body's bytes bound the tokens of all the text in it, including anything in `params`. The fixed allowances cover the framing a vendor's chat template adds, which is not in the body.
- output: `max_output_tokens`, the limit sent with the request.

**Settling.** When a response arrives, the reservation is settled with the cost of the tokens the vendor reports. A response that refused the request before any work, a 4xx status or 503 or 529 (overload), releases it. Every other outcome leaves the reservation open and counted as spent at its full amount: a reply that never arrived, another 5xx status (it may have come after the model ran), a response that cannot be read, a crash, an interrupted write. A resumed run counts the open reservations of its ledger, so it starts no lower than where it stopped. `authoring-spend reconcile` closes an open reservation with the amount the vendor's usage page shows for it and a recorded reason; nothing else does. The vendors' idempotency keys are not used: not every vendor offers them for these endpoints, and the reservation already counts every attempt.

The ledger is appended to and never rewritten. A line that cannot be read is the trace of a write that a crash interrupted, and is ignored: a reservation is on disk before its request is sent, so an interrupted reservation was never sent, and an interrupted settlement leaves its reservation open, counted at its upper bound. Round files and `run.json` are written aside and renamed, so a crash leaves the old file or the new one, never a part of one.

**Stopping.** When an attempt is refused, the runner writes a round file with the status `stopped` and the figures behind the refusal (the spend of every run, of the other runs one by one, of the open reservations, the worst case of the attempt and the cap), logs it, writes the scores of what was completed and exits with 1. The bound is conservative, so a run stops somewhat before the cap. Continuing a stopped run with a larger cap counts what was already spent; `run.json` records the run's total as `spent_usd` and the whole budget under `budget`.

## Results

```
run.json                                           configuration (no key), plan of cells, status
run.log                                            one line per call and per stop
spend.jsonl                                        the spend ledger: every reservation and how it ended
scores.json                                        the numbers
rescore.json                                       the numbers recomputed by `rescore`
recordings/<task>/<model>/<language>/round-<n>.json
```

A round file holds the conversation sent, the request body and the response body as they went over the wire (headers are never recorded), the answer text, the stop reason, the attempts, the billed tokens and the cost, the extracted files and the checker's verdict and diagnostics. Keys come only from the environment variables the configuration names, and nothing the runner writes may hold one, should a vendor ever echo it. Before a file is serialised, every string in it, object keys included and at any depth, has each key the run read replaced by `[redacted]`, in each form it can take in text: as it is, JSON-escaped with and without escaped non-ASCII, and percent-encoded. The redaction works on the decoded strings, so the escaping of JSON cannot hide a key from it; an error body from a vendor is redacted before it is cut to its first 2,000 characters, so the cut cannot leave part of a key. The serialised text and every decoded string are then checked again, and a file or log line that would still hold a key is not written: the run fails instead. The recordings are enough to re-score without any model call: `rescore` re-extracts the files from each recorded answer, runs the checker again and recomputes the costs from the recorded tokens and the recorded prices. With the same checker it gives the same numbers as the run.

## Committed runs

A measured run is committed under `../results/<run-name>/` with its configuration as `config.yaml` (prices and model identifiers, no key) and a `REPORT.md` beside the files above, and is listed in [`../results/runs.json`](../results/runs.json), the index of the committed runs. Nothing in a committed run is edited after it is committed.

A run depends on code that keeps changing: the tasks, guides and preamble, the checker and the schemas and tooling of the specification it reads, and the runner. `run` therefore writes `provenance.json` when it starts: the git tree id of the repository's root at `HEAD`, which names that code by its content (unlike a commit id, it survives a rewrite of history that keeps the content), and under `checker` what checks the run, which the tree does not name: `{"backend": "reference"}`, or for the `processgrid` backend its languages and the engine's name, version, SHA-256 of its wheel and source (`wheel` or `index`), read from the backend's lock. A `provenance.json` without `checker` is of a run checked by the reference checker. It refuses to start while any of those inputs (`benchmarks/authoring` apart from `results/`, `schemas`, `profiles`, `conformance` and `tools`) differs from `HEAD`, staged, changed, deleted or untracked, and refuses to continue a run at any other tree than the one it started at, or with another checker. The configuration file given to `run` is exempt: it is recorded with the run. The two runs of 2026-11-30 were measured before the runner recorded a tree; theirs was assigned afterwards, as the tree of the revision at which they were committed and verified to re-score exactly, and their `provenance.json` says so.

`authoring-run committed --results ../results --bench ..` is the repository's check of the committed runs:

- The index and the directories agree: every directory is a listed run or listed as not a run, every listed run holds `config.yaml`, `run.json`, `scores.json`, `provenance.json` and at least one recorded round (and `spend.jsonl`, for a run whose tree was recorded when it started), and at least one run is listed.
- Every recorded round agrees with its response body, as the current runner reads it (no checker is involved).
- Every run is **replayed at its own tree**: the tree is extracted from git into a temporary directory and that tree's runner, with that tree's checker, re-scores the run with `rescore --check`. A result edited by hand or a recording edited after the run fails it; a later change of the checker does not, because the run stands for what it measured. The tree must be in the clone: a shallow clone fails with a message saying to fetch the whole history. The engine's wheel of a run checked by the `processgrid` backend is not in the tree while the engine is taken from a local wheel (`backend-processgrid/wheels/` is ignored by git), so before the replay the wheel that the tree's lock pins is staged into the extracted tree, at the path the lock names. The tree's lock is read, whatever the lock of the checkout says now, and is never rewritten; it must pin the SHA-256 that the run's `provenance.json` records. The replay looks for a file with that SHA-256, under any name, in `backend-processgrid/wheels/` of this checkout and in the directory the environment variable `AUTHORING_ENGINE_WHEELS` names. It refuses a file of the pinned name with another SHA-256, naming both, and without any file it fails saying how to stage one ([the procedure](../README.md#replaying-a-run-checked-with-a-local-wheel)); such a run is reported as not replayed. Keep the wheel of every engine a committed run was checked with in one of them. A lock that takes the engine from a package index needs nothing staged.
- The run the index names as the **baseline**, if any, must also re-score exactly at the current revision, with the current checker. The baseline is the run whose numbers the repository stands behind now; the index may name none (`"baseline": null`), and the verdict line says which was checked. A baseline whose checker cannot be used here, such as the `processgrid` backend without its engine, is reported as not re-scored, with the reason, and fails the check; it is never reported as differing.

After a change that alters verdicts (a checker fix, a changed task), no committed run is edited. The baseline, if one is named, then fails; the gate is restored by measuring a new run at the new revision, committing it and naming it the baseline, or by naming no baseline. To become the baseline a run must be measured by `run` from a clean checkout (so its `provenance.json` records the tree it ran at), committed so that its tree stays in the history (commit it on top of the revision it measured, not squashed into other changes), listed in `runs.json`, and re-score exactly at the current revision.

Re-scoring cannot replace a new run: a correction round depends on the diagnostics the model was given, and an answer that a changed checker would reject has no recorded next round. A run is therefore measured again, and its numbers stand only for the version they were measured on, after any change to:

- the schemas of the specification or the static rules the checker applies;
- the diagnostics the checker returns, their codes or their messages;
- the expression profile or the checker of an expression language;
- the task set, the preamble, a guide or the format of the prompt;
- a configured model, when its vendor retires or replaces it.

The repository's `authoring-benchmark` workflow runs a committed configuration with the vendors' keys from the repository's secrets. It starts only by hand, by someone with write access to the repository, never on a push or a pull request, so a fork never receives the keys; it uploads the results as an artifact to review and commit.

## The numbers

Per cell (task, model, language): `solved_first` (F), `solved` within the correction rounds (P), `rounds_used` (the index of the solving round, 0 for the first attempt, or every round allowed when none solved it), `attempts`, input and output tokens, cost, and whether the cell is `complete`.

Per model and language: F and P as shares of the tasks, the counts behind them, the mean rounds used over the cells that called the model, tokens and cost.

Per language: F and P averaged over the frontier models, which is what the decision rule compares, and the same over the small models. A task a language cannot express counts as not solved; a cell the run did not complete counts as not solved and `complete` is `false`. Shares are fractions between 0 and 1, rounded to six places.

## The scripted model

The provider `fake` answers from a script and calls nothing. It is how the runner is tested, and a dry run of a configuration:

```yaml
default:                       # answers of every task without its own
  - solution: true
answers:
  <task-id>:
    <language> | "*":
      - wrong: misspelt-field  # round 0: the task's wrong solution of that name
      - solution: true         # round 1: the reference solution
      - text: "..."            # a literal answer
      - files: {path: text}    # these files
      - error: "..."           # the call fails
```

The answer of round `n` is the `n`-th entry; later rounds repeat the last. Without an entry it answers with the reference solution. It counts one token per four bytes.

## Checks

```sh
cd benchmarks/authoring/runner
uv run --locked ruff check . && uv run --locked ruff format --check .
uv run --locked pyright && uv run --locked mypy
uv run --locked pytest
```

The tests use a small benchmark of their own under `tests/fixtures/bench` and a stand-in checker; coverage must stay at 90 % or more.
