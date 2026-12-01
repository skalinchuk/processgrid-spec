"""The spend cap: one budget for every run, a reservation before every HTTP attempt, a ledger.

The cap (``spend_cap_usd``) is the budget of every run recorded beside the results directory:
the runs in the directories that share its parent directory and hold a run's files
(``run.json`` or ``spend.jsonl``). Before each HTTP attempt that a vendor could bill, every retry
included, the runner reserves the most the attempt can cost and appends the reservation to the
ledger ``spend.jsonl`` of the results directory, flushed to disk, before the request is sent.
It refuses the attempt unless

    spend of the other runs + spend of this run + its open reservations + the new reservation
    <= cap

When a response arrives, the reservation is settled with the cost of the tokens the vendor
reports. A response that refuses the request before any work (a client error, 4xx, or the
statuses 503 and 529, overload) releases it: vendors do not bill those. Anything else that
leaves the outcome unknown, a lost reply, a server error that may have come after the model
ran, a response that cannot be read, a crash, an interrupted write, leaves the reservation
open, and an open reservation counts as spent, in this run and when the run is resumed, until
it is reconciled by hand with the vendor's bill and a recorded reason (``authoring-spend
reconcile``).

The ledger is a file of JSON lines, appended to and never rewritten. A line that cannot be
read is the trace of a write interrupted by a crash and is ignored: a reservation is written
before its request is sent, so an interrupted reservation was never sent; an interrupted
settlement leaves its reservation open, which counts it at its upper bound.

A run that predates the ledger has no ``spend.jsonl``; its spend is the larger of the
``spent_usd`` of its ``run.json`` and the sum of the ``cost_usd`` of its recorded rounds.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO, cast

from .config import Price
from .jsonvalue import DataError, JsonObject, JsonValue, as_int, as_number, as_object, as_str
from .providers import Secrets

LEDGER = "spend.jsonl"
RUN_FILE = "run.json"
REQUEST_OVERHEAD_TOKENS = 64
MESSAGE_OVERHEAD_TOKENS = 16


class SpendError(RuntimeError):
    """A ledger or a budget that cannot be read or used."""


class SpendCapReachedError(Exception):
    """An attempt refused because it could take the spend above the cap."""

    def __init__(self, message: str, details: JsonObject) -> None:
        super().__init__(message)
        self.details = details


def input_token_bound(body: bytes, messages: int) -> int:
    """An upper bound on the input tokens a vendor can bill for the request ``body``.

    Every token of a vendor's tokeniser stands for at least one byte of UTF-8 text: byte-level
    BPE tokens are byte sequences, and SentencePiece falls back to single bytes. JSON encoding
    never shortens a string (an escape takes more bytes than the character it stands for), so
    the bytes of the request body bound the tokens of every text in it: the conversation, and
    anything in ``params`` too. The body also carries the field names and punctuation, which
    are not billed. What a vendor adds that is not in the body is the framing of its chat
    template; that is given 16 tokens per message and 64 per request, more than any vendor's
    template uses.
    """
    return len(body) + REQUEST_OVERHEAD_TOKENS + MESSAGE_OVERHEAD_TOKENS * messages


def refused_unbilled(status: int) -> bool:
    """Whether a response with ``status`` refused the request before any work was billed."""
    return 400 <= status < 500 or status in (503, 529)


def _usd(value: float) -> float:
    return round(value, 6)


@dataclass
class LedgerState:
    """What a ledger adds up to."""

    carried: float = 0.0
    settled: float = 0.0
    outstanding: dict[int, float] = field(default_factory=dict[int, float])
    closed: set[int] = field(default_factory=set[int])
    next_id: int = 1
    torn: int = 0

    @property
    def open_usd(self) -> float:
        """The open reservations, counted as spent."""
        return sum(self.outstanding.values())

    @property
    def total(self) -> float:
        """Everything the run counts as spent."""
        return self.carried + self.settled + self.open_usd

    def apply(self, entry: JsonObject) -> None:
        """Add one line of the ledger."""
        kind = as_str(entry.get("kind"), "kind")
        if kind == "open":
            self.carried += as_number(entry.get("carried_usd"), "carried_usd")
            return
        ident = as_int(entry.get("id"), "id")
        self.next_id = max(self.next_id, ident + 1)
        if kind == "reserve":
            if ident not in self.closed:
                self.outstanding[ident] = as_number(entry.get("usd"), "usd")
        elif kind in ("settle", "reconcile"):
            self.settled += as_number(entry.get("usd"), "usd")
            self.outstanding.pop(ident, None)
            self.closed.add(ident)
        elif kind == "release":
            self.outstanding.pop(ident, None)
            self.closed.add(ident)
        elif kind != "lost":
            raise DataError(f"unknown kind {kind!r}")


def read_ledger(path: Path) -> LedgerState:
    """Add up a ledger. Lines that cannot be read are counted as torn and ignored."""
    state = LedgerState()
    if not path.is_file():
        return state
    for line in path.read_bytes().decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        try:
            entry = as_object(json.loads(line), "entry")
            state.apply(entry)
        except (ValueError, DataError):
            state.torn += 1
    return state


def recorded_spend(directory: Path) -> float:
    """What the run recorded in ``directory`` spent: its ledger, or for a run that predates the
    ledger, the larger of its recorded ``spent_usd`` and the sum of its rounds' costs."""
    ledger = directory / LEDGER
    if ledger.is_file():
        return read_ledger(ledger).total
    try:
        recorded = 0.0
        run_file = directory / RUN_FILE
        if run_file.is_file():
            run = as_object(json.loads(run_file.read_text(encoding="utf-8")), RUN_FILE)
            spent = run.get("spent_usd")
            recorded = 0.0 if spent is None else as_number(spent, "spent_usd")
        rounds = 0.0
        for path in sorted((directory / "recordings").rglob("round-*.json")):
            record = as_object(json.loads(path.read_text(encoding="utf-8")), path.name)
            if record.get("status") == "ok":
                rounds += as_number(record.get("cost_usd"), f"{path.name}: cost_usd")
    except (OSError, ValueError, DataError) as error:
        raise SpendError(f"{directory.name}: its spend cannot be read: {error}") from error
    total = max(recorded, rounds)
    if not math.isfinite(total) or total < 0:
        raise SpendError(f"{directory.name}: its recorded spend {total} is not a valid amount")
    return total


def holds_run(directory: Path) -> bool:
    """Whether ``directory`` holds the files of a run."""
    return (directory / RUN_FILE).is_file() or (directory / LEDGER).is_file()


def other_runs(results: Path) -> dict[str, float]:
    """The spend of every run beside ``results``: the directories under the same parent that
    hold a run's files, ``results`` itself excepted."""
    own = results.resolve()
    parent = own.parent
    if not parent.is_dir():
        return {}
    return {
        child.name: recorded_spend(child)
        for child in sorted(parent.iterdir())
        if child.is_dir() and child.resolve() != own and holds_run(child)
    }


class Ledger:
    """The append-only spend ledger of one results directory."""

    def __init__(self, root: Path, secrets: Secrets, clock: Callable[[], str]) -> None:
        self.root = root
        self.path = root / LEDGER
        self.secrets = secrets
        self.clock = clock
        self.state = read_ledger(self.path)

    def append(self, entry: JsonObject) -> None:
        """Append one line and force it to disk before returning."""
        data = self.secrets.redact_value({**entry, "at": self.clock()})
        line = json.dumps(data, sort_keys=True)
        if self.secrets.leaks(line):
            raise SpendError(f"{LEDGER}: a secret survived the redaction; nothing was written")
        self.state.apply(as_object(data, "entry"))
        created = not self.path.exists()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as ledger:
            if ledger.tell() > 0:
                with self.path.open("rb") as existing:
                    existing.seek(-1, os.SEEK_END)
                    if existing.read(1) != b"\n":
                        # The trace of an interrupted write: keep it on a line of its own.
                        ledger.write(b"\n")
            ledger.write(line.encode("utf-8") + b"\n")
            ledger.flush()
            os.fsync(ledger.fileno())
        if created:
            with contextlib.suppress(OSError):
                directory = os.open(self.root, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)

    def reconcile(self, ident: int, usd: float, reason: str) -> None:
        """Replace an open reservation with the amount the vendor's bill shows."""
        if ident not in self.state.outstanding:
            raise SpendError(f"reservation {ident} is not open")
        if not math.isfinite(usd) or usd < 0:
            raise SpendError("the amount must be a finite number, not negative")
        if not reason.strip():
            raise SpendError("a reason is required")
        self.append({"kind": "reconcile", "id": ident, "usd": _usd(usd), "reason": reason})


@dataclass
class Budget:
    """The cap, the spend of the other runs and the ledger of this one."""

    cap: float
    others: dict[str, float]
    ledger: Ledger

    @staticmethod
    def open(cap: float, root: Path, secrets: Secrets, clock: Callable[[], str]) -> Budget:
        """The budget of the run in ``root``. When the ledger is created, what the run had
        recorded before it had one is carried into it."""
        others = other_runs(root)
        ledger = Ledger(root, secrets, clock)
        if not ledger.path.exists():
            carried = recorded_spend(root)
            ledger.append({"kind": "open", "carried_usd": _usd(carried)})
        return Budget(cap, others, ledger)

    @property
    def others_usd(self) -> float:
        """What the other runs spent."""
        return sum(self.others.values())

    @property
    def run_usd(self) -> float:
        """What this run counts as spent, its open reservations included."""
        return self.ledger.state.total

    @property
    def total_usd(self) -> float:
        """What every run counts as spent."""
        return self.others_usd + self.run_usd

    def summary(self) -> JsonObject:
        """The budget as JSON data, for the record of a run."""
        return {
            "cap_usd": self.cap,
            "other_runs_usd": _usd(self.others_usd),
            "other_runs": {name: _usd(usd) for name, usd in self.others.items()},
            "run_usd": _usd(self.run_usd),
            "open_reservations_usd": _usd(self.ledger.state.open_usd),
            "open_reservations": list[JsonValue](sorted(self.ledger.state.outstanding)),
            "total_usd": _usd(self.total_usd),
        }

    def meter(
        self,
        *,
        where: JsonObject,
        price: Price,
        max_output_tokens: int,
        messages: int,
    ) -> CallMeter:
        """The meter of one call: ``where`` names the cell and round in the ledger."""
        return CallMeter(self, where, price, max_output_tokens, messages)


class CallMeter:
    """Reserves before every attempt of one call and settles its response."""

    def __init__(
        self,
        budget: Budget,
        where: JsonObject,
        price: Price,
        max_output_tokens: int,
        messages: int,
    ) -> None:
        self.budget = budget
        self.where = where
        self.price = price
        self.max_output_tokens = max_output_tokens
        self.messages = messages
        self.attempts = 0
        self.current: int | None = None

    def before_attempt(self, body: bytes) -> None:
        """Reserve the most the attempt can cost, or refuse it."""
        self.attempts += 1
        bound = input_token_bound(body, self.messages)
        worst = self.price.cost(bound, self.max_output_tokens)
        budget = self.budget
        projected = budget.total_usd + worst
        if not (math.isfinite(projected) and projected <= budget.cap):
            details: JsonObject = {
                **budget.summary(),
                "spent_usd": _usd(budget.total_usd),
                "worst_case_usd": _usd(worst),
                "worst_case_input_tokens": bound,
                "worst_case_output_tokens": self.max_output_tokens,
                "attempt": self.attempts,
            }
            raise SpendCapReachedError(
                f"spend cap reached: spent {budget.total_usd:.6f} USD over every run "
                f"({budget.others_usd:.6f} USD by other runs, "
                f"{budget.ledger.state.open_usd:.6f} USD in open reservations), "
                f"attempt {self.attempts} may cost up to {worst:.6f} USD, "
                f"the cap is {budget.cap:.2f} USD",
                details,
            )
        ident = budget.ledger.state.next_id
        budget.ledger.append(
            {
                "kind": "reserve",
                "id": ident,
                **self.where,
                "attempt": self.attempts,
                "usd": _usd(worst),
                "input_tokens": bound,
                "output_tokens": self.max_output_tokens,
            }
        )
        self.current = ident

    def after_status(self, status: int) -> None:
        """A response that is not a success: release the reservation if nothing was billed."""
        if self.current is None:
            return
        if refused_unbilled(status):
            reason = f"HTTP {status}: refused before any work, not billed"
            self.budget.ledger.append({"kind": "release", "id": self.current, "reason": reason})
        else:
            self.lost(f"HTTP {status}: the vendor may have billed it")
        self.current = None

    def lost(self, reason: str) -> None:
        """An attempt whose outcome is unknown: its reservation stays counted as spent."""
        if self.current is None:
            return
        self.budget.ledger.append({"kind": "lost", "id": self.current, "reason": reason})
        self.current = None

    def settle(self, input_tokens: int, output_tokens: int) -> float:
        """Record the cost of the response to the last attempt, and return it."""
        if self.current is None:
            raise SpendError("a response was settled that no reservation was made for")
        cost = self.price.cost(input_tokens, output_tokens)
        self.budget.ledger.append(
            {
                "kind": "settle",
                "id": self.current,
                "usd": _usd(cost),
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            }
        )
        self.current = None
        return cost


# --------------------------------------------------------------------------- command line


def _status(results: Path, out: TextIO) -> None:
    state = read_ledger(results / LEDGER)
    others = other_runs(results)
    out.write(f"this run: {state.total:.6f} USD, of which open reservations:\n")
    for ident, usd in sorted(state.outstanding.items()):
        out.write(f"  reservation {ident}: {usd:.6f} USD\n")
    if state.torn:
        out.write(f"{state.torn} unreadable line(s) ignored\n")
    for name, usd in others.items():
        out.write(f"other run {name}: {usd:.6f} USD\n")
    out.write(f"every run: {state.total + sum(others.values()):.6f} USD\n")


def main(argv: Sequence[str] | None = None, *, out: TextIO | None = None) -> int:
    """``authoring-spend``: show the spend of a run, or reconcile an open reservation."""
    stdout = out if out is not None else sys.stdout
    parser = argparse.ArgumentParser(
        prog="authoring-spend", description="Show or reconcile the spend ledger of a run."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="what the run and the runs beside it spent")
    status.add_argument("--results", type=Path, required=True, help="results directory")
    fix = commands.add_parser(
        "reconcile", help="replace an open reservation with the amount the vendor billed"
    )
    fix.add_argument("--results", type=Path, required=True, help="results directory")
    fix.add_argument("--reservation", type=int, required=True, help="id of the reservation")
    fix.add_argument("--usd", type=float, required=True, help="what the vendor billed for it")
    fix.add_argument("--reason", required=True, help="how the amount was established")
    args = parser.parse_args(argv)
    results = cast(Path, args.results)
    try:
        if args.command == "reconcile":
            ledger = Ledger(results, Secrets(), _now)
            ledger.reconcile(
                cast(int, args.reservation), cast(float, args.usd), cast(str, args.reason)
            )
            stdout.write(f"reservation {args.reservation} reconciled\n")
        _status(results, stdout)
    except SpendError as error:
        stdout.write(f"authoring-spend: {error}\n")
        return 2
    return 0


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
