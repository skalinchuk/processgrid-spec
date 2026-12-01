# Runner of the authoring benchmark

The runner gives every task of the authoring benchmark to every configured model in every configured expression language, checks each answer with the reference checker, returns the checker's diagnostics to the model for up to three correction rounds, records every call, and computes the numbers the benchmark reports. It is its own uv project; the package is `authoring_runner` and the command `authoring-run`.

## Commands

Run from this directory, or pass `--project benchmarks/authoring/runner` to `uv run`:

```sh
uv run authoring-run config --config ../config.example.yaml      # what is still missing
uv run authoring-run run --config my-config.yaml --results ../results/<run-name>
uv run authoring-run rescore --results ../results/<run-name> --bench ..
uv run authoring-run rescore --results ../results/<run-name> --bench .. --check
```

- `config` checks a configuration and lists the placeholders and missing prices that keep it from a measured run. Exit 0 when it is ready, 1 when it is not.
- `run` runs the benchmark, or continues the run already recorded in `--results`. `--bench` is the benchmark directory (the one with `preamble.md`, `guides/` and `tasks/`); it defaults to the directory of the configuration file. `--task ID` (repeatable) runs only the named tasks. Exit 0 when every cell completed, 1 when the spend cap or a failed call stopped the run, 2 on a usage or configuration error.
- `rescore` recomputes every number of a recorded run from its recordings, without calling any model, and writes `rescore.json` (or `--output`) beside `scores.json`. With `--check` it writes nothing and exits 1 unless the recomputed numbers are exactly the recorded `scores.json`, byte for byte.

`run` and `rescore` call `check_solution` of the reference checker (package `authoring_checker`), which must be installed in the runner's environment. Tests inject a stand-in instead.

## Configuration

[`config.example.yaml`](../config.example.yaml) is the template: three vendors, a frontier and a small model each, a spend cap of US$150. Copy it and replace the placeholders.

| Key | Meaning |
| --- | --- |
| `spend_cap_usd` | The run stops before any call that could take the spend above this. |
| `languages` | The arms of the benchmark: `cel`, `jsonata`, `jmespath`. |
| `correction_rounds` | Correction rounds after the first attempt (default 3). |
| `timeout_s` | Seconds to wait for one response. |
| `retry` | `attempts`, `initial_delay_s`, `max_delay_s` for transient errors. |
| `models[].name` | Label of the model in the results: lower case, unique. |
| `models[].provider` | `anthropic`, `openai`, `google`, or `fake` for the scripted model. |
| `models[].model` | The identifier pinned at the vendor. A value in angle brackets is a placeholder. |
| `models[].tier` | `frontier` or `small`. The decision rule averages over the frontier models. |
| `models[].key_env` | The environment variable that holds the key. The key itself is never in a file. |
| `models[].price` | `input_per_million` and `output_per_million`, in US dollars. |
| `models[].max_output_tokens` | The output limit sent with each call (default 8192); also the worst case the cap assumes. |
| `models[].base_url` | Optional: another endpoint of the same API. |
| `models[].params` | Optional: more fields of the vendor's request body, such as `temperature` or a reasoning setting; for Google, `generationConfig` is merged with the output limit. |
| `models[].script` | For `fake` only: the script of answers, relative to the configuration file. |

Adding a model is adding an entry. The run refuses a configuration that still holds a placeholder or lacks a price. Every number must be finite: the cap and `timeout_s` positive, the prices and the retry delays not negative, `max_output_tokens` between 1 and 1,000,000. YAML reads `.nan` and `.inf` as numbers, and a NaN would make every comparison with the cap false, so the configuration is refused before any model is built.

## Prompt and answers

The first message of a task is the preamble, the guide of the language, the task's `prompt.md`, the list of files to return and the starting files, each as a fenced block whose info string carries `path=<path>` — the same format the model answers in. Only the guide differs between the languages of one task. Everything goes in one user message, with no system prompt, so the three vendors get the same text.

From an answer the runner takes every fenced block (backticks or tildes, three or more) whose info string has `path=<path>`, with the path in plain form or quoted. Anything outside such blocks is ignored. A path that is absolute or contains `..` is not a file; a block without a path or never closed is not one either; these are listed in the recording under `extraction.ignored`. When a path occurs twice the later block wins. The checker receives the extracted files and adds the starting files for the paths the answer does not contain; a missing output is its validity failure.

When an answer does not solve the task, the next message is a fixed sentence and the checker's `diagnostics`, exactly, as JSON. The conversation so far is sent again with it. A cell ends when an answer solves the task or after the first attempt and `correction_rounds` corrections. A task a language cannot express (`inexpressible`) is not sent and counts as not solved.

## The adapters

Each adapter is written against the vendor's HTTP API with the standard library, without a vendor SDK:

| Provider | Endpoint | Key header | Output limit | Input tokens | Output tokens |
| --- | --- | --- | --- | --- | --- |
| `anthropic` | `POST /v1/messages` | `x-api-key` | `max_tokens` | `input_tokens` plus cache creation and cache reads | `output_tokens` |
| `openai` | `POST /v1/chat/completions` | `authorization: Bearer` | `max_completion_tokens` | `prompt_tokens` | `completion_tokens` (reasoning included) |
| `google` | `POST /v1beta/models/<model>:generateContent` | `x-goog-api-key` | `generationConfig.maxOutputTokens` | `promptTokenCount` | `candidatesTokenCount` plus `thoughtsTokenCount` |

The answer is the text of the response; Anthropic's non-text blocks and Google's thought parts are left out. HTTP statuses 408, 409, 425, 429, 500, 502, 503, 504 and 529, and a request that got no response, are retried with exponential back-off (`initial_delay_s`, doubled each time, at most `max_delay_s`, or the `Retry-After` the vendor sent). Any other status, a response that cannot be read, or retries that ran out end the call as failed: the run records it and stops with exit 1. Running the same command again continues it.

## Tokens, cost and the spend cap

The tokens of a call are those the vendor reports as billed; the cost is the tokens times the configured prices. Before every call the runner adds to the spend so far the worst case of the call: every UTF-8 byte of the conversation as an input token (tokenisers never take more), plus 16 per message and 64 per request, and `max_output_tokens` output tokens. If that sum is above `spend_cap_usd`, the call is not made: the runner writes a round file with the status `stopped`, the spend so far, the worst case and the cap, logs it, writes the scores of what was completed and exits with 1. The bound is conservative, so a run stops somewhat before the cap. Continuing a stopped run with a larger cap counts what was already spent.

## Results

```
run.json                                           configuration (no key), plan of cells, status
run.log                                            one line per call and per stop
scores.json                                        the numbers
rescore.json                                       the numbers recomputed by `rescore`
recordings/<task>/<model>/<language>/round-<n>.json
```

A round file holds the conversation sent, the request body and the response body as they went over the wire (headers are never recorded), the answer text, the stop reason, the attempts, the billed tokens and the cost, the extracted files and the checker's verdict and diagnostics. Keys come only from the environment variables the configuration names, and nothing the runner writes may hold one, should a vendor ever echo it. Before a file is serialised, every string in it, object keys included and at any depth, has each key the run read replaced by `[redacted]`, in each form it can take in text: as it is, JSON-escaped with and without escaped non-ASCII, and percent-encoded. The redaction works on the decoded strings, so the escaping of JSON cannot hide a key from it; an error body from a vendor is redacted before it is cut to its first 2,000 characters, so the cut cannot leave part of a key. The serialised text and every decoded string are then checked again, and a file or log line that would still hold a key is not written: the run fails instead. The recordings are enough to re-score without any model call: `rescore` re-extracts the files from each recorded answer, runs the checker again and recomputes the costs from the recorded tokens and the recorded prices. With the same checker it gives the same numbers as the run.

## Committed runs

A measured run is committed under `../results/<run-name>/` with its configuration as `config.yaml` (prices and model identifiers, no key) and a `REPORT.md` beside the files above. The repository's verification re-scores every committed run with `rescore --check`, so a result edited by hand, a recording edited after the run, or a change that alters a verdict of a recorded answer fails it. Nothing in a committed run is edited; when the check fails, the run is measured again.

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
