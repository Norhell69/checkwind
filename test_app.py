import math
import sys
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app  # noqa: E402  (importowanie nie uruchamia interfejsu)


def r(us, xus, em, au, b10, b3):
    return dict(us=us, xus=xus, em=em, au=au, b10=b10, b3=b3)


# ------------------------------------------------------------ drzewo decyzyjne

@pytest.mark.parametrize(
    "case, expected",
    [
        (r(20, 9, 15, -2, -5, 3), "us"),       # akcje USA biją wszystko
        (r(12.71, 9.73, 21.45, -2.17, -5.15, 2.71), "em"),  # dane z raportu: EM
        (r(12, 15, 9, -2, -5, 3), "xus"),      # World ex-US > EM
        (r(8, 9, 9, -2, -5, 3), "em"),         # akcje, S&P nie bije obu, remis XUSE = EM -> EM
        (r(1, 9, 15, 8, -5, 3), "au"),         # akcje przegrywają, złoto > obligacje 3M
        (r(1, 9, 15, 4, 6, 3), "au"),          # złoto bije 3M, nawet gdy 10Y jest lepsze
        (r(1, 9, 15, 2, 6, 5), "b10"),         # złoto <= 3M, 10Y > 3M
        (r(1, 9, 15, 2, 1, 5), "b3"),          # wszystko przegrywa z 3M
        (r(3, 9, 15, 2, 1, 3), "b3"),          # remis S&P = 3M: ostre porównanie, nie akcje
        (r(5, 9, 15, 5, 1, 3), "au"),          # remis S&P = złoto: nie akcje, złoto > 3M
    ],
)
def test_decide(case, expected):
    win, steps = decide_ok(case)
    assert win == expected
    assert steps  # zawsze jakiś ślad


def decide_ok(case):
    return app.decide(case)


# ------------------------------------------------------------ zwroty

def test_trailing_return_and_missing_history():
    idx = pd.bdate_range("2025-01-01", "2026-12-15")
    s = pd.Series(np.linspace(100, 200, len(idx)), index=idx)
    val = app.trailing_return(s, pd.Timestamp("2026-11-30"))
    start = s[:pd.Timestamp("2025-11-30")].iloc[-1]
    end = s[:pd.Timestamp("2026-11-30")].iloc[-1]
    assert val == pytest.approx((end / start - 1) * 100)
    short = s["2026-06-01":]
    assert math.isnan(app.trailing_return(short, pd.Timestamp("2026-11-30")))


def test_last_month_end():
    idx = pd.bdate_range("2026-10-01", "2026-12-15")
    assert app.last_month_end(idx) == pd.Timestamp("2026-11-30")


def test_drop_open_session_and_month_end_on_first_day():
    idx = pd.bdate_range("2026-10-01", "2026-12-01")
    now = pd.Timestamp("2026-12-01 10:00")
    closed = app.drop_open_session(pd.DataFrame({"a": range(len(idx))}, index=idx), now)
    assert closed.index[-1] == pd.Timestamp("2026-11-30")
    assert app.last_month_end(closed.index, now) == pd.Timestamp("2026-11-30")


# ------------------------------------------------------------ pełny interfejs z podmienionym Yahoo

def fake_download(symbols, **kwargs):
    idx = pd.bdate_range("2024-12-01", "2026-12-15")
    rng = np.random.default_rng(0)
    drift = {"EIMI.L": 0.0009, "CSPX.L": 0.0005, "XUSE.AS": 0.0004, "4GLD.DE": 0.0001,
             "CBU0.L": -0.0001, "ZPR1.DE": 0.00015, "EURUSD=X": 0.0}
    base = {"EURUSD=X": 1.1}
    data = {
        s: 100 * base.get(s, 1) * np.exp(np.cumsum(drift.get(s, 0) + rng.normal(0, 0.002, len(idx))))
        for s in symbols
    }
    return pd.concat({"Close": pd.DataFrame(data, index=idx)}, axis=1)


def test_ui_runs_end_to_end():
    from streamlit.testing.v1 import AppTest

    with mock.patch("yfinance.download", fake_download):
        at = AppTest.from_file(str(Path(app.__file__)), default_timeout=30).run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    assert any("SELECT" in c.value for c in at.code)
    html_out = " ".join(m.value for m in at.markdown)
    assert "gm-t" in html_out and "wybrane" in html_out
    assert any("emocje" in c.value for c in at.caption)
