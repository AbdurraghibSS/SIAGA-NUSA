"""drop_known: baris yang sudah ada di DB tidak dikirim ulang, yang masih bisa berubah tetap dikirim."""

from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace

import pandas as pd

from pipeline import db


def _known(monkeypatch, rows):
    """DB palsu: setiap query mengembalikan `rows`; SQL dan parameternya dicatat."""
    calls = []
    conn = SimpleNamespace(execute=lambda sql, params: calls.append((str(sql), params)) or rows)
    monkeypatch.setattr(db, "engine", SimpleNamespace(connect=lambda: nullcontext(conn)))
    return calls


def test_only_missing_runs_are_sent(monkeypatch):
    t1, t2 = pd.Timestamp("2026-12-15T01:00Z"), pd.Timestamp("2026-12-15T02:00Z")
    df = pd.DataFrame({"location": ["jakarta", "jakarta", "bogor"], "issued_at": [t1, t2, t1], "v": [1, 2, 3]})
    calls = _known(monkeypatch, [("jakarta", t1.to_pydatetime())])
    out = db.drop_known(df, "forecast_hourly", ("location", "issued_at"), "issued_at")
    assert out["v"].tolist() == [2, 3]
    assert calls[0][1] == {"lo": t1, "hi": t2, "location": ["jakarta", "bogor"]}


def test_recent_rows_always_sent_even_if_known(monkeypatch):
    old, new = date(2026, 10, 1), date(2026, 12, 14)
    df = pd.DataFrame({"point": ["a", "a"], "date": [old, new], "v": [1, 2]})
    _known(monkeypatch, [("a", old), ("a", new)])
    out = db.drop_known(df, "river_daily", ("point", "date"), "date", before=date(2026, 11, 15))
    assert out["v"].tolist() == [2]


def test_empty_db_sends_everything_and_empty_frame_skips_query(monkeypatch):
    df = pd.DataFrame({"location": ["a"], "issued_at": [pd.Timestamp("2026-12-15T01:00Z")]})
    calls = _known(monkeypatch, [])
    assert len(db.drop_known(df, "t", ("location", "issued_at"), "issued_at")) == 1
    assert db.drop_known(df.iloc[:0], "t", ("location", "issued_at"), "issued_at").empty
    assert len(calls) == 1
