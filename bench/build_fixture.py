"""Build the deterministic benchmark fixture: a small Python package (ledgerlib) with one root-cause bug,
a large developer guide holding the conventions a feature must follow, visible tests and hidden graders.

  python build_fixture.py <out_dir>     -> <out_dir>/workspace (agent-visible) and <out_dir>/hidden (graders)
"""
from __future__ import annotations

import random
import sys
import textwrap
from pathlib import Path

FILES = {
"ledgerlib/__init__.py": '''
"""ledgerlib: a tiny double-entry-ish ledger used by the reporting service."""
from .errors import LedgerError
from .ledger import Ledger, Txn
from .money import convert, quantize
from .reports import monthly_totals

__all__ = ["LedgerError", "Ledger", "Txn", "convert", "quantize", "monthly_totals"]
''',
"ledgerlib/errors.py": '''
class LedgerError(Exception):
    """Every library error. `code` is one of the codes in docs/DEVGUIDE.md (Errors and error codes)."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
''',
"ledgerlib/money.py": '''
from decimal import ROUND_HALF_EVEN, Decimal

from .errors import LedgerError

# Rates to EUR. Kept static on purpose: tests must be deterministic.
RATES = {"EUR": Decimal("1"), "USD": Decimal("0.92"), "GBP": Decimal("1.17"), "INR": Decimal("0.011")}
CENT = Decimal("0.01")


def quantize(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_EVEN)


def convert(amount: Decimal, src: str, dst: str) -> Decimal:
    """Convert between currencies through EUR. Unrounded; callers quantize once at the end."""
    if src not in RATES or dst not in RATES:
        raise LedgerError("E_CURRENCY", f"unknown currency {src}->{dst}")
    return amount * RATES[src] / RATES[dst]
''',
"ledgerlib/ledger.py": '''
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .errors import LedgerError
from .money import convert, quantize


@dataclass(frozen=True)
class Txn:
    id: str
    day: date
    account: str
    amount: Decimal
    currency: str = "EUR"
    category: str = "misc"
    memo: str = ""


def _in_range(day: date, start: date | None, end: date | None) -> bool:
    return (start is None or day >= start) and (end is None or day < end)


class Ledger:
    def __init__(self, txns=()):
        self._txns: list[Txn] = []
        for t in txns:
            self.add(t)

    def add(self, txn: Txn) -> None:
        if any(t.id == txn.id for t in self._txns):
            raise LedgerError("E_DUPLICATE", txn.id)
        if not isinstance(txn.amount, Decimal):
            raise LedgerError("E_AMOUNT_TYPE", f"{txn.id}: amount must be Decimal")
        self._txns.append(txn)

    def txns(self, account: str | None = None, start: date | None = None, end: date | None = None) -> list[Txn]:
        return [t for t in self._txns
                if (account is None or t.account == account) and _in_range(t.day, start, end)]

    def balance(self, account: str, as_of: date, currency: str = "EUR") -> Decimal:
        total = sum((convert(t.amount, t.currency, currency) for t in self.txns(account, None, as_of)), Decimal("0"))
        return quantize(total)
''',
"ledgerlib/reports.py": '''
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from .ledger import Ledger
from .money import convert, quantize


def monthly_totals(ledger: Ledger, year: int, currency: str = "EUR") -> dict[int, Decimal]:
    """Net total per month (1-12) in `currency`."""
    out = {}
    for month in range(1, 13):
        last = calendar.monthrange(year, month)[1]
        txns = ledger.txns(start=date(year, month, 1), end=date(year, month, last))
        out[month] = quantize(sum((convert(t.amount, t.currency, currency) for t in txns), Decimal("0")))
    return out
''',
"tests/test_ledger.py": '''
from datetime import date
from decimal import Decimal

import pytest

from ledgerlib import Ledger, LedgerError, Txn


def make():
    return Ledger([
        Txn("t1", date(2026, 3, 1), "cash", Decimal("100.00")),
        Txn("t2", date(2026, 3, 15), "cash", Decimal("-30.00"), category="food"),
        Txn("t3", date(2026, 3, 20), "cash", Decimal("10.00"), "USD", "food"),
    ])


def test_balance_before_any():
    assert make().balance("cash", date(2026, 2, 28)) == Decimal("0.00")


def test_balance_counts_transactions_on_the_as_of_day():
    # A balance "as of" a day includes that day's transactions.
    assert make().balance("cash", date(2026, 3, 15)) == Decimal("70.00")


def test_duplicate_id_rejected():
    with pytest.raises(LedgerError) as e:
        Ledger([Txn("x", date(2026, 1, 1), "a", Decimal("1")), Txn("x", date(2026, 1, 2), "a", Decimal("1"))])
    assert e.value.code == "E_DUPLICATE"
''',
}

HIDDEN = {
"test_hidden_debug.py": '''
from datetime import date
from decimal import Decimal

from ledgerlib import Ledger, Txn, monthly_totals


def L():
    return Ledger([
        Txn("a", date(2026, 1, 31), "cash", Decimal("5.00")),
        Txn("b", date(2026, 2, 1), "cash", Decimal("7.00")),
        Txn("c", date(2026, 2, 28), "cash", Decimal("11.00")),
    ])


def test_balance_inclusive():
    assert L().balance("cash", date(2026, 2, 1)) == Decimal("12.00")


def test_monthly_totals_include_last_day():
    m = monthly_totals(L(), 2026)
    assert m[1] == Decimal("5.00") and m[2] == Decimal("18.00")


def test_txns_range_inclusive_both_ends():
    assert [t.id for t in L().txns(start=date(2026, 1, 31), end=date(2026, 2, 28))] == ["a", "b", "c"]
''',
"test_hidden_feature.py": '''
import dataclasses
from datetime import date
from decimal import Decimal

import pytest

import ledgerlib
from ledgerlib import Ledger, LedgerError, Txn


def L():
    return Ledger([
        Txn("1", date(2026, 5, 2), "cash", Decimal("-10.005"), "EUR", "food"),
        Txn("2", date(2026, 5, 3), "cash", Decimal("-20.00"), "USD", "travel"),
        Txn("3", date(2026, 5, 4), "cash", Decimal("-5.005"), "EUR", "food"),
        Txn("4", date(2026, 5, 5), "cash", Decimal("-500.00"), "EUR", "transfer"),
        Txn("5", date(2026, 5, 6), "card", Decimal("-18.40"), "EUR", "travel"),
        Txn("6", date(2026, 6, 9), "cash", Decimal("-99.00"), "EUR", "food"),
    ])


def summary(**kw):
    return ledgerlib.category_summary(L(), date(2026, 5, 2), date(2026, 5, 20), **kw)


def test_exported():
    assert "category_summary" in ledgerlib.__all__ and "CategoryTotal" in ledgerlib.__all__


def test_values_sorted_and_transfers_excluded():
    rows = summary()
    assert [r.category for r in rows] == ["travel", "food"]          # by absolute total desc
    travel, food = rows
    assert travel.total == Decimal("-36.80") and travel.count == 2   # -18.40 + (-20 USD = -18.40 EUR)
    assert food.total == Decimal("-15.01") and food.count == 2       # sum -15.010 then round once; per-line rounding gives -15.00


def test_currency_param():
    rows = summary(currency="USD")
    assert rows[0].category == "travel" and rows[0].total == Decimal("-40.00")


def test_unknown_currency_error_code():
    with pytest.raises(LedgerError) as e:
        summary(currency="XYZ")
    assert e.value.code == "E_CURRENCY"


def test_value_object_frozen():
    row = summary()[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        row.total = Decimal("0")


def test_empty_range_is_empty_list():
    assert ledgerlib.category_summary(L(), date(2027, 1, 1), date(2027, 1, 31)) == []
''',
}

RELEVANT = {
"Money and rounding": """All amounts are `decimal.Decimal`. Never use float for money, not even in tests.
Convert currencies with `ledgerlib.money.convert`, which does not round. Round once, at the very end of a
calculation, with `ledgerlib.money.quantize` (two places, ROUND_HALF_EVEN, also called banker's rounding).
Rounding each line before summing is a bug: it drifts by a cent on long reports.""",
"Date ranges": """Every date range in the public API is inclusive on both ends: `start <= day <= end`.
This includes `Ledger.txns(start, end)`, `Ledger.balance(as_of)` (everything up to and including `as_of`)
and every report. The helper `_in_range` in ledger.py is the single place that implements the rule; fix range
bugs there, not in callers.""",
"Value objects": """Value objects returned by the library are frozen dataclasses (`@dataclass(frozen=True)`).
Callers must not be able to mutate a report row.""",
"Public API and __all__": """A function or class is public only when it is listed in `ledgerlib/__init__.py`
`__all__` and imported there. New public names must be added to `__all__` in the same change.""",
"Reports": """Reports never include internal transfers: transactions whose category is `transfer` are skipped
by every report. Category summaries return one row per category with the fields `category`, `total` (net,
in the requested currency) and `count`. Rows are sorted by the absolute value of `total`, largest first;
ties are sorted by category name. An empty range returns an empty list, never None. The report currency
defaults to EUR; an unknown currency raises `LedgerError` with the code given in the error table.""",
}

ERROR_CODES = [("E_CURRENCY", "unknown or unsupported currency code"), ("E_DUPLICATE", "transaction id already present"),
               ("E_AMOUNT_TYPE", "amount is not a Decimal"), ("E_RANGE", "start is after end"),
               ("E_ACCOUNT", "unknown account"), ("E_LOCKED", "period is closed"), ("E_IMPORT", "malformed import row"),
               ("E_SCHEMA", "storage schema mismatch"), ("E_IO", "storage read or write failed"),
               ("E_PERMISSION", "caller lacks the ledger role"), ("E_RATE_STALE", "rate table older than 24 h"),
               ("E_CATEGORY", "category not in the chart of accounts"), ("E_CONFLICT", "concurrent edit detected")]

FILLER_TOPICS = ["Repository layout", "Local setup", "Running tests", "Continuous integration", "Commit messages",
                 "Code review", "Logging", "Configuration", "Command line interface", "Storage format",
                 "Schema migrations", "Importers", "Exporters", "Internationalisation", "Performance budgets",
                 "Security", "Dependency policy", "Deprecation policy", "Release process", "Hotfixes",
                 "Documentation style", "Benchmarks", "Observability", "Incident response", "Glossary", "FAQ"]
WORDS = ("module service pipeline report export import cache index worker queue release branch review owner "
         "schema column record batch window retry timeout budget metric alert dashboard config flag default "
         "fixture snapshot baseline profile trace span sample replica shard tenant region quota token").split()


def filler(rng: random.Random, topic: str) -> str:
    paras = []
    for _ in range(rng.randint(3, 5)):
        sents = []
        for _ in range(rng.randint(3, 6)):
            w = rng.sample(WORDS, 6)
            sents.append(f"The {w[0]} {rng.choice(['should', 'must', 'may', 'can'])} keep its {w[1]} and {w[2]} "
                         f"{rng.choice(['separate from', 'in step with', 'ahead of', 'behind'])} the {w[3]} "
                         f"{w[4]}, so the {w[5]} stays {rng.choice(['predictable', 'cheap', 'auditable', 'small'])}.")
        paras.append(" ".join(sents))
    if rng.random() < 0.5:
        paras.append("\n".join(f"- `{rng.choice(WORDS)}.{rng.choice(WORDS)}`: {rng.randint(1, 500)} "
                               f"{rng.choice(['ms', 'MB', 'rows', 'seconds', 'items'])}" for _ in range(rng.randint(3, 7))))
    return f"## {topic}\n\n" + "\n\n".join(textwrap.fill(p, 110) if not p.startswith("-") else p for p in paras)


def guide() -> str:
    rng = random.Random(42)
    secs = [(t, filler(rng, t)) for t in FILLER_TOPICS]
    for i, (title, body) in enumerate(RELEVANT.items()):
        secs.insert(4 + i * 5, (title, f"## {title}\n\n{body}"))
    table = "## Errors and error codes\n\nRaise `LedgerError(code, message)` for every failure. Codes:\n\n| code | meaning |\n|---|---|\n" + \
        "\n".join(f"| `{c}` | {m} |" for c, m in ERROR_CODES)
    secs.insert(12, ("Errors", table))
    return "# ledgerlib developer guide\n\nRead the section you need. Conventions here are binding.\n\n" + \
        "\n\n".join(b for _, b in secs) + "\n"


def build(out: Path) -> None:
    ws, hid = out / "workspace", out / "hidden"
    for rel, body in FILES.items():
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body.lstrip("\n"), encoding="utf-8")
    (ws / "docs").mkdir(exist_ok=True)
    (ws / "docs" / "DEVGUIDE.md").write_text(guide(), encoding="utf-8")
    (ws / "pytest.ini").write_text("[pytest]\naddopts = -q\ntestpaths = tests\n", encoding="utf-8")
    hid.mkdir(parents=True, exist_ok=True)
    for rel, body in HIDDEN.items():
        (hid / rel).write_text(body.lstrip("\n"), encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
