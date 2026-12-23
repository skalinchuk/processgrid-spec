"""The spend cap: a reservation before every HTTP attempt, a ledger that survives lost replies,
crashes and interrupted writes, and one budget shared by every run beside the results."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from authoring_runner.config import Price
from authoring_runner.jsonvalue import JsonObject, JsonValue, as_object, read_json
from authoring_runner.providers import HttpResponse, Secrets
from authoring_runner.recording import Cell, Recorder
from authoring_runner.spend import (
    LEDGER,
    Budget,
    CallMeter,
    Ledger,
    SpendError,
    input_token_bound,
    other_runs,
    read_ledger,
    refused_unbilled,
)
from authoring_runner.spend import main as spend_main

from .conftest import StubChecker, write_config
from .test_run import no_sleep, run_cli

KEY = "sk-test-0123456789"
ANSWER = "```yaml path=processes/route.yaml\nkind: Process\n```\n"


@dataclass
class MeteredTransport:
    """A vendor that bills every request it receives, whether or not its reply arrives.

    It bills the worst a vendor could: one input token per byte of the request and the full
    output limit. ``lose`` lists the requests (counted from 1) whose reply is lost after billing.
    """

    input_per_million: float
    output_per_million: float
    max_output_tokens: int
    lose: frozenset[int] = frozenset()
    billed: float = 0.0
    sent: list[JsonObject] = field(default_factory=list[JsonObject])

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> HttpResponse:
        del url, headers, timeout
        self.sent.append(as_object(json.loads(body), "body"))
        input_tokens = len(body)
        self.billed += (
            input_tokens * self.input_per_million + self.max_output_tokens * self.output_per_million
        ) / 1_000_000
        if len(self.sent) in self.lose:
            raise TimeoutError("the reply was lost")
        reply = {
            "content": [{"type": "text", "text": ANSWER}],
            "usage": {"input_tokens": input_tokens, "output_tokens": self.max_output_tokens},
        }
        return HttpResponse(200, {}, json.dumps(reply).encode())


def anthropic_config(
    directory: Path,
    cap: float,
    *,
    output_per_million: float = 700.0,
    max_output_tokens: int = 1000,
    attempts: int = 4,
    **extra: object,
) -> Path:
    model: dict[str, object] = {
        "name": "a",
        "provider": "anthropic",
        "model": "id",
        "tier": "frontier",
        "key_env": "VENDOR_KEY",
        "price": {"input_per_million": 1.0, "output_per_million": output_per_million},
        "max_output_tokens": max_output_tokens,
    }
    return write_config(
        directory,
        [model],
        cap=cap,
        languages=["cel"],
        correction_rounds=0,
        retry={"attempts": attempts, "initial_delay_s": 0, "max_delay_s": 0},
        **extra,
    )


def run_metered(
    config: Path,
    bench: Path,
    results: Path,
    transport: object,
    checker: StubChecker,
    *tasks: str,
) -> tuple[int, str, str]:
    selected = [arg for task in tasks for arg in ("--task", task)]
    return run_cli(
        "run", "--config", str(config), "--bench", str(bench), "--results", str(results),
        *selected, check=checker, env={"VENDOR_KEY": KEY}, transport=transport, sleep=no_sleep,
    )  # fmt: skip


def test_a_lost_first_reply_cannot_take_the_vendor_bill_above_the_cap(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    """One call may cost up to about US$0.70; the cap is US$1. The first reply is lost after
    the vendor billed it, so a retry would take the bill to about US$1.40."""
    config = anthropic_config(tmp_path / "conf", cap=1.0)
    transport = MeteredTransport(1.0, 700.0, 1000, lose=frozenset({1}))
    code, _, err = run_metered(
        config, bench, tmp_path / "runs" / "probe", transport, checker, "route-sample"
    )
    assert code == 1, err
    assert "spend cap" in err
    assert len(transport.sent) == 1
    assert transport.billed <= 1.0


def ledger_entries(results: Path) -> list[JsonObject]:
    entries: list[JsonObject] = []
    for line in (results / LEDGER).read_text(encoding="utf-8").splitlines():
        try:
            entries.append(as_object(json.loads(line), "entry"))
        except ValueError:
            continue
    return entries


def kinds(results: Path) -> list[str]:
    return [str(e["kind"]) for e in ledger_entries(results)]


def recorded_costs(results: Path) -> float:
    total = 0.0
    for path in (results / "recordings").rglob("round-*.json"):
        record = as_object(read_json(path), "round")
        if record["status"] == "ok":
            total += float(str(record["cost_usd"]))
    return total


def test_every_attempt_is_reserved_before_it_is_sent_and_a_lost_reply_stays_spent(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    results = tmp_path / "runs" / "one"
    entries_at_send: list[list[str]] = []

    class Watching(MeteredTransport):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            entries_at_send.append(kinds(results))
            return super().post(url, headers, body, timeout)

    transport = Watching(1.0, 700.0, 1000, lose=frozenset({1}))
    code, _, err = run_metered(config, bench, results, transport, checker, "route-sample")
    assert code == 0, err
    # Each request went out only after its reservation was on disk.
    assert entries_at_send == [["open", "reserve"], ["open", "reserve", "lost", "reserve"]]
    assert kinds(results) == ["open", "reserve", "lost", "reserve", "settle"]
    state = read_ledger(results / LEDGER)
    assert list(state.outstanding) == [1]
    # The lost reply counts at its upper bound, which covers what the vendor billed.
    assert state.total >= transport.billed
    assert state.total > recorded_costs(results)
    run = as_object(read_json(results / "run.json"), "run")
    assert run["spent_usd"] == round(state.total, 6)
    assert as_object(run["budget"], "budget")["open_reservations"] == [1]


def test_a_crash_before_the_reply_leaves_the_reservation_counted_on_resume(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    config = anthropic_config(tmp_path / "conf", cap=1.0)
    results = tmp_path / "runs" / "one"

    class Crashing(MeteredTransport):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            super().post(url, headers, body, timeout)
            raise KeyboardInterrupt

    crashing = Crashing(1.0, 700.0, 1000)
    with pytest.raises(KeyboardInterrupt):
        run_metered(config, bench, results, crashing, checker, "route-sample")
    assert kinds(results) == ["open", "reserve"]

    # Resumed: the open reservation counts as spent, so no second request is sent.
    transport = MeteredTransport(1.0, 700.0, 1000)
    code, _, err = run_metered(config, bench, results, transport, checker, "route-sample")
    assert code == 1
    assert "open reservations" in err
    assert transport.sent == []
    assert crashing.billed + transport.billed <= 1.0
    stopped = as_object(read_json(results / "recordings/route-sample/a/cel/round-0.json"), "r")
    spend = as_object(stopped["spend"], "spend")
    assert spend["open_reservations"] == [1]
    assert float(str(spend["spent_usd"])) + float(str(spend["worst_case_usd"])) > 1.0

    # Reconciled with the vendor's bill and a reason, the run continues.
    out = io.StringIO()
    args = ["--results", str(results), "--reservation", "1", "--usd", "0.25"]
    assert spend_main(["reconcile", *args, "--reason", "vendor usage page"], out=out) == 0
    assert "reservation 1 reconciled" in out.getvalue()
    reconcile = ledger_entries(results)[-1]
    assert (reconcile["kind"], reconcile["reason"], reconcile["usd"]) == (
        "reconcile", "vendor usage page", 0.25,
    )  # fmt: skip
    code, _, err = run_metered(config, bench, results, transport, checker, "route-sample")
    assert code == 0, err
    assert len(transport.sent) == 1
    assert read_ledger(results / LEDGER).outstanding == {}


def test_an_interrupted_write_keeps_the_cost_counted(
    tmp_path: Path, bench: Path, checker: StubChecker, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    results = tmp_path / "runs" / "one"
    original = Recorder.write_round

    def interrupted(self: Recorder, cell: Cell, index: int, record: JsonObject) -> None:
        # The first write of a paid answer, which records it before it is checked.
        if record.get("status") in ("unscored", "ok"):
            partial = self.round_path(cell, index).with_name(".partial")
            partial.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text('{"status": "o', encoding="utf-8")
            raise OSError("disk full")
        original(self, cell, index, record)

    monkeypatch.setattr(Recorder, "write_round", interrupted)
    transport = MeteredTransport(1.0, 700.0, 1000)
    with pytest.raises(OSError, match="disk full"):
        run_metered(config, bench, results, transport, checker, "route-sample")
    assert not (results / "recordings/route-sample/a/cel/round-0.json").exists()
    first = read_ledger(results / LEDGER).total
    assert first == pytest.approx(transport.billed, abs=1e-5)
    # A torn line, as a crash in the middle of a ledger write leaves it.
    with (results / LEDGER).open("ab") as ledger:
        ledger.write(b'{"kind": "reserve", "id": 9, "us')

    monkeypatch.setattr(Recorder, "write_round", original)
    code, _, err = run_metered(config, bench, results, transport, checker, "route-sample")
    assert code == 0, err
    state = read_ledger(results / LEDGER)
    assert state.torn == 1
    assert state.total == pytest.approx(transport.billed, abs=1e-5)
    assert state.total > recorded_costs(results)
    assert kinds(results) == ["open", "reserve", "settle", "reserve", "settle"]


def write_legacy_run(directory: Path, spent: float | None, rounds: list[float]) -> None:
    """A run recorded before the ledger existed."""
    directory.mkdir(parents=True)
    run: JsonObject = {"format": 1, "status": "complete"}
    if spent is not None:
        run["spent_usd"] = spent
    (directory / "run.json").write_text(json.dumps(run), encoding="utf-8")
    for index, cost in enumerate(rounds):
        path = directory / "recordings" / "t" / "m" / "cel" / f"round-{index}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"status": "ok", "cost_usd": cost}), encoding="utf-8")
    error = directory / "recordings" / "t" / "m" / "cel" / f"round-{len(rounds)}.json"
    error.parent.mkdir(parents=True, exist_ok=True)
    error.write_text(json.dumps({"status": "error"}), encoding="utf-8")


def test_sibling_runs_consume_the_budget(tmp_path: Path, bench: Path, checker: StubChecker) -> None:
    runs = tmp_path / "runs"
    write_legacy_run(runs / "pilot", 0.3, [0.1, 0.2])
    write_legacy_run(runs / "crashed", None, [0.25])
    (runs / "eligibility").mkdir()
    (runs / "eligibility" / "python.json").write_text("{}", encoding="utf-8")
    (runs / "notes.md").write_text("not a run", encoding="utf-8")
    config = anthropic_config(tmp_path / "conf", cap=1.0)

    # 0.55 USD spent beside it leaves less than one call's worst case of about 0.70 USD.
    transport = MeteredTransport(1.0, 700.0, 1000)
    results = runs / "measured"
    code, _, err = run_metered(config, bench, results, transport, checker, "route-sample")
    assert code == 1
    assert "0.550000 USD by other runs" in err
    assert transport.sent == []
    stopped = as_object(read_json(results / "recordings/route-sample/a/cel/round-0.json"), "r")
    spend = as_object(stopped["spend"], "spend")
    assert spend["other_runs"] == {"crashed": 0.25, "pilot": 0.3}

    # A run with a ledger counts by its ledger: here it spent nearly nothing.
    cheap = anthropic_config(tmp_path / "cheap", cap=1.0, output_per_million=1.0)
    code, _, err = run_metered(cheap, bench, runs / "second", transport, checker, "route-sample")
    assert code == 0, err
    second = read_ledger(runs / "second" / LEDGER).total
    assert other_runs(results) == pytest.approx({"crashed": 0.25, "pilot": 0.3, "second": second})

    # A neighbour whose spend cannot be read stops the run before anything is sent.
    (runs / "broken").mkdir()
    (runs / "broken" / "run.json").write_text("{", encoding="utf-8")
    code, _, err = run_metered(cheap, bench, runs / "third", transport, checker, "route-sample")
    assert code == 2
    assert "broken: its spend cannot be read" in err
    (runs / "broken" / "run.json").write_text('{"spent_usd": NaN}', encoding="utf-8")
    with pytest.raises(SpendError, match="not a valid amount"):
        other_runs(results)


def test_a_run_resumed_from_before_the_ledger_carries_its_spend(
    tmp_path: Path, bench: Path, checker: StubChecker
) -> None:
    results = tmp_path / "runs" / "old"
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    transport = MeteredTransport(1.0, 700.0, 1000)
    assert run_metered(config, bench, results, transport, checker, "route-sample")[0] == 0
    spent = read_ledger(results / LEDGER).total
    (results / LEDGER).unlink()
    assert run_metered(config, bench, results, transport, checker, "route-sample")[0] == 0
    assert ledger_entries(results)[0]["carried_usd"] == round(spent, 6)
    assert read_ledger(results / LEDGER).total == pytest.approx(spent, abs=1e-6)


@pytest.mark.parametrize(
    ("status", "released"),
    [(400, True), (429, True), (503, True), (529, True), (500, False), (502, False),
     (504, False)],
)  # fmt: skip
def test_refused_requests_release_their_reservation_and_others_stay_spent(
    tmp_path: Path, bench: Path, checker: StubChecker, status: int, released: bool
) -> None:
    config = anthropic_config(tmp_path / "conf", cap=100.0)
    results = tmp_path / "runs" / "one"

    class Failing(MeteredTransport):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> HttpResponse:
            response = super().post(url, headers, body, timeout)
            return HttpResponse(status, {}, b"no") if len(self.sent) == 1 else response

    transport = Failing(1.0, 700.0, 1000)
    run_metered(config, bench, results, transport, checker, "route-sample")
    assert kinds(results)[2] == ("release" if released else "lost")
    assert (1 in read_ledger(results / LEDGER).outstanding) is not released


def test_the_input_bound_covers_the_whole_request(tmp_path: Path, bench: Path) -> None:
    del tmp_path, bench
    text = 'é\n"\\\U0001d11e' * 50
    body = json.dumps({"messages": [{"role": "user", "content": text}]}).encode()
    assert input_token_bound(body, 1) >= len(text.encode("utf-8")) + 64 + 16
    assert input_token_bound(body, 3) == len(body) + 64 + 48
    for status in (401, 404, 408, 413, 429, 503, 529):
        assert refused_unbilled(status)
    for status in (200, 500, 502, 504):
        assert not refused_unbilled(status)


def test_ledger_rules(tmp_path: Path) -> None:
    secrets = Secrets()
    secrets.add('sk-a"b-0123456789')
    ledger = Ledger(tmp_path / "run", secrets, lambda: "now")
    ledger.append({"kind": "open", "carried_usd": 0.5})
    ledger.append({"kind": "reserve", "id": 1, "usd": 2.0, "note": 'sk-a"b-0123456789'})
    assert "sk-a" not in (tmp_path / "run" / LEDGER).read_text(encoding="utf-8")
    ledger.append({"kind": "settle", "id": 7, "usd": 0.25})
    assert ledger.state.total == pytest.approx(2.75)
    with pytest.raises(SpendError, match="not open"):
        ledger.reconcile(7, 0.1, "bill")
    with pytest.raises(SpendError, match="finite"):
        ledger.reconcile(1, float("nan"), "bill")
    with pytest.raises(SpendError, match="finite"):
        ledger.reconcile(1, -1.0, "bill")
    with pytest.raises(SpendError, match="reason"):
        ledger.reconcile(1, 0.1, " ")
    ledger.reconcile(1, 0.0, "the vendor shows no charge")
    assert read_ledger(tmp_path / "run" / LEDGER).total == pytest.approx(0.75)
    with (tmp_path / "run" / LEDGER).open("a", encoding="utf-8") as file:
        file.write('\n{"kind": "refund", "id": 3}\n[1]\n')
    assert read_ledger(tmp_path / "run" / LEDGER).torn == 2

    def unchanged(value: JsonValue) -> JsonValue:
        return value

    ledger.secrets.redact_value = unchanged  # type: ignore[method-assign]
    with pytest.raises(SpendError, match="secret"):
        ledger.append({"kind": "lost", "id": 1, "reason": 'sk-a"b-0123456789'})

    meter = CallMeter(
        Budget(1.0, {}, Ledger(tmp_path / "other", Secrets(), lambda: "now")),
        {}, Price(1.0, 1.0), 10, 1,
    )  # fmt: skip
    meter.lost("nothing open")
    meter.after_status(500)
    with pytest.raises(SpendError, match="no reservation"):
        meter.settle(1, 1)
    assert not (tmp_path / "other" / LEDGER).exists()
    assert other_runs(tmp_path / "absent" / "run") == {}


def test_spend_command_shows_and_refuses(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_legacy_run(runs / "pilot", 0.3, [])
    ledger = Ledger(runs / "one", Secrets(), lambda: "now")
    ledger.append({"kind": "reserve", "id": 1, "usd": 2.0})
    with (runs / "one" / LEDGER).open("ab") as file:
        file.write(b'{"torn')
    out = io.StringIO()
    assert spend_main(["status", "--results", str(runs / "one")], out=out) == 0
    text = out.getvalue()
    assert "reservation 1: 2.000000 USD" in text
    assert "1 unreadable line(s) ignored" in text
    assert "other run pilot: 0.300000 USD" in text
    assert "every run: 2.300000 USD" in text
    out = io.StringIO()
    args = ["--results", str(runs / "one"), "--reservation", "5", "--usd", "1"]
    assert spend_main(["reconcile", *args, "--reason", "x"], out=out) == 2
    assert "not open" in out.getvalue()
