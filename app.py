"""Gold Momentum: gdzie płynie hajs. Miesięczny wybór jednej klasy aktywów.

Algorytm (stopy zwrotu z 12 miesięcy, w USD):
  1. S&P 500 > złoto i S&P 500 > obligacje 3M  -> akcje, w przeciwnym razie złoto/obligacje
  2. akcje: S&P 500 > World ex-US i EM -> S&P 500; inaczej World ex-US > EM ? World ex-US : EM
  3. złoto: złoto > obligacje 3M -> złoto; inaczej obligacje
  4. obligacje: 10Y > 3M -> obligacje 10Y; inaczej obligacje 3M
"""
from __future__ import annotations

import html
import math

import pandas as pd
import streamlit as st
import yfinance as yf

ACCENT = "#5E7D4F"
MONTHS = 12

# klucz, klasa aktywów, pełna nazwa, ticker Yahoo, ticker XTB, waluta notowania
DEFAULTS = [
    ("us", "Akcje USA", "iShares Core S&P 500 UCITS ETF (Acc)", "CSPX.L", "CSPX.UK", "USD"),
    ("xus", "Akcje rozwinięte poza USA", "iShares MSCI World ex-USA UCITS ETF (Acc)", "XUSE.AS", "IXUA.DE", "USD"),
    ("em", "Rynki wschodzące", "iShares Core MSCI EM IMI UCITS ETF (Acc)", "EIMI.L", "EIMI.UK", "USD"),
    ("au", "Złoto", "Xetra-Gold (ETC)", "4GLD.DE", "4GLD.DE", "EUR"),
    ("b10", "Obligacje USA 7–10 lat", "iShares $ Treasury Bond 7-10yr UCITS ETF (Acc)", "CBU0.L", "CBU0.UK", "USD"),
    ("b3", "Obligacje USA 1–3 mies.", "State Street SPDR Bloomberg 1-3 Month T-Bill UCITS ETF (Acc)", "ZPR1.DE", "ZPR1.DE", "USD"),
]
COLS = ["k", "Klasa aktywów", "Pełna nazwa", "Ticker Yahoo", "Ticker XTB", "Waluta"]
ID = {"us": "CSPX", "xus": "XUSE", "em": "EMIM", "au": "GOLD", "b10": "BND_7_10", "b3": "BND_1_3"}


# ---------------------------------------------------------------- logika (czyste funkcje)

def decide(r: dict[str, float]) -> tuple[str, list[str]]:
    """Wejście: zwroty 12M (%) dla kluczy us, xus, em, au, b10, b3. Wyjście: (zwycięzca, kroki).

    Wszystkie porównania są ostre (>), zgodnie ze schematem. Remis XUSE vs EM daje EM.
    """
    q = lambda k: f"{r[k]:.2f}"  # noqa: E731
    tf = lambda b: "TRUE" if b else "FALSE"  # noqa: E731

    s1 = r["us"] > r["au"] and r["us"] > r["b3"]
    steps = [
        "[1] CSPX > GOLD && CSPX > BND_1_3",
        f"    {q('us')} > {q('au')} && {q('us')} > {q('b3')}  =>  {tf(s1)}",
    ]
    if s1:  # sekcja akcji
        s2 = r["us"] > r["xus"] and r["us"] > r["em"]
        steps += [
            "[2] CSPX > XUSE && CSPX > EMIM",
            f"    {q('us')} > {q('xus')} && {q('us')} > {q('em')}  =>  {tf(s2)}",
        ]
        if s2:
            win = "us"
        else:
            s3 = r["xus"] > r["em"]
            win = "xus" if s3 else "em"
            steps += [
                "[3] XUSE > EMIM ? XUSE : EMIM   // remis => EMIM",
                f"    {q('xus')} > {q('em')}  =>  {tf(s3)}",
            ]
    else:  # sekcja złota, potem obligacji
        s2 = r["au"] > r["b3"]
        steps += ["[2] GOLD > BND_1_3", f"    {q('au')} > {q('b3')}  =>  {tf(s2)}"]
        if s2:
            win = "au"
        else:
            s3 = r["b10"] > r["b3"]
            win = "b10" if s3 else "b3"
            steps += [
                "[3] BND_7_10 > BND_1_3 ? BND_7_10 : BND_1_3",
                f"    {q('b10')} > {q('b3')}  =>  {tf(s3)}",
            ]
    return win, steps


def trailing_return(s: pd.Series, end: pd.Timestamp, months: int = MONTHS) -> float:
    """Zwrot (%) od ostatniego zamknięcia na lub przed (end - months) do zamknięcia na lub przed end."""
    s = s.dropna()
    start = end - pd.DateOffset(months=months)
    at_end, at_start = s[:end], s[:start]
    if at_end.empty or at_start.empty:  # za krótka historia
        return math.nan
    return (at_end.iloc[-1] / at_start.iloc[-1] - 1) * 100


def last_month_end(index: pd.DatetimeIndex, today: pd.Timestamp | None = None) -> pd.Timestamp:
    """Ostatnia sesja poprzedniego miesiąca kalendarzowego (data sygnału)."""
    first_of_month = pd.Timestamp(today if today is not None else index[-1]).replace(day=1).normalize()
    return index[index < first_of_month][-1]


def drop_open_session(df: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """Usuwa wiersze z dzisiejszą datą, bo dzisiejsza świeczka może być jeszcze nieustalona."""
    return df[df.index < now.normalize()]


def returns(prices: pd.DataFrame, inst: pd.DataFrame, end: pd.Timestamp) -> dict[str, float]:
    return {k: trailing_return(prices[row["Ticker Yahoo"]], end) for k, row in inst.iterrows()}


# ---------------------------------------------------------------- dane

@st.cache_data(ttl=1800, show_spinner="Pobieram ceny z Yahoo Finance…")
def load_prices(tickers: tuple[str, ...], currencies: tuple[str, ...]):
    """Zwraca (ceny w USD, ceny w walucie notowania, data ostatniej realnej sesji każdego tickera)."""
    fx = sorted({c for c in currencies if c != "USD"})
    symbols = list(dict.fromkeys([*tickers, *[f"{c}USD=X" for c in fx]]))
    raw = yf.download(symbols, period="3y", auto_adjust=True, progress=False)["Close"]
    if isinstance(raw, pd.Series):
        raw = raw.to_frame(symbols[0])
    raw.index = pd.to_datetime(raw.index).tz_localize(None)
    raw = raw.sort_index()
    last_obs = raw.apply(lambda col: col.last_valid_index())  # przed uzupełnieniem luk
    raw = raw.ffill()  # różne kalendarze giełd
    out = pd.DataFrame(index=raw.index)
    local = pd.DataFrame(index=raw.index)
    for t, c in zip(tickers, currencies):
        local[t] = raw[t]
        out[t] = raw[t] if c == "USD" else raw[t] * raw[f"{c}USD=X"]
    return out, local, last_obs


def audit_table(usd: pd.DataFrame, local: pd.DataFrame, last_obs: pd.Series,
                inst: pd.DataFrame, windows: list[tuple[str, pd.Timestamp]]) -> pd.DataFrame:
    """Daty i ceny użyte w obliczeniach, do porównania z historią na Yahoo."""
    rows = []
    for label, end in windows:
        cut = end - pd.DateOffset(months=MONTHS)
        for _, row in inst.iterrows():
            t = row["Ticker Yahoo"]
            lp, up = local[t].dropna(), usd[t].dropna()
            a, b = lp[:cut], lp[:end]
            if a.empty or b.empty:
                continue
            rows.append({
                "Okno": label, "Ticker": t, "Waluta": row["Waluta"],
                "Ostatnia sesja w danych": last_obs.get(t).date() if pd.notna(last_obs.get(t)) else None,
                "Data start": a.index[-1].date(), "Cena start": a.iloc[-1],
                "Data koniec": b.index[-1].date(), "Cena koniec": b.iloc[-1],
                "Kurs start": up[:cut].iloc[-1] / a.iloc[-1], "Kurs koniec": up[:end].iloc[-1] / b.iloc[-1],
                "Zwrot w walucie notowania (%)": (b.iloc[-1] / a.iloc[-1] - 1) * 100,
                "Zwrot 12M w USD (%)": (up[:end].iloc[-1] / up[:cut].iloc[-1] - 1) * 100,
            })
    return pd.DataFrame(rows)


def default_df() -> pd.DataFrame:
    return pd.DataFrame(DEFAULTS, columns=COLS).set_index("k")


# ---------------------------------------------------------------- interfejs

CSS = f"""
<style>
.gm-card {{background:#0e1513;border:1px solid #1f2e29;border-radius:14px;padding:24px 26px;height:100%}}
.gm-hero {{border-color:#3a5230;background:linear-gradient(180deg,#121b14,#0e1513)}}
.gm-side {{border-style:dashed;background:#131d1a}}
.gm-lab {{font-size:12px;font-weight:600;letter-spacing:.08em;color:#93aaa0;text-transform:uppercase}}
.gm-big {{font-size:40px;font-weight:700;color:{ACCENT};line-height:1.2;margin:6px 0}}
.gm-mid {{font-size:24px;font-weight:700;margin:6px 0}}
.gm-sub {{color:#93aaa0;font-size:14px}}
</style>
"""


CSS_EXTRA = """
<style>
.gm-t-wrap{overflow-x:auto;border:1px solid #1f2e29;border-radius:12px;background:#0e1513}
.gm-t{width:100%;border-collapse:collapse;font-size:14px;color:#e8f3ee}
.gm-t th{text-align:left;font-size:12px;color:#93aaa0;font-weight:600;padding:10px 12px;background:#131d1a;border-bottom:1px solid #1f2e29}
.gm-t td{padding:11px 12px;border-bottom:1px solid #1f2e29;vertical-align:top}
.gm-t tr:last-child td{border-bottom:0}
.gm-t tr.win td{background:#18241a;font-weight:700}
.gm-t .num{text-align:right;white-space:nowrap}
.gm-t .fn{font-size:12px;font-weight:400;color:#93aaa0;margin-top:2px}
.gm-tag{font-size:11px;font-weight:700;color:#fff;background:#5E7D4F;border-radius:99px;padding:2px 8px;margin-left:8px}
.gm-show-sm{display:none}
@media (max-width:640px){
  .block-container{padding:1rem .75rem 3rem !important}
  h1{font-size:2rem !important}
  .gm-card{padding:18px}
  .gm-big{font-size:28px}
  .gm-mid{font-size:20px}
  .gm-t{font-size:13px}
  .gm-t th,.gm-t td{padding:9px 8px}
  .gm-hide-sm{display:none}
  .gm-show-sm{display:block}
  [data-testid="stCode"] pre{font-size:11px}
}
</style>
"""


def pct(v: float) -> str:
    return f"{v:+.2f}".replace(".", ",") + "%"


def card(cls: str, label: str, name: str, big: bool, value: float, detail: str) -> str:
    size = "gm-big" if big else "gm-mid"
    return (
        f'<div class="gm-card {cls}"><div class="gm-lab">{html.escape(label)}</div>'
        f'<div class="{size}">{html.escape(name)}</div>'
        f'<div class="gm-sub">{html.escape(detail)}</div>'
        f'<div style="font-weight:600;margin-top:6px">{pct(value)} 12M w USD</div></div>'
    )


def results_table(inst: pd.DataFrame, r_sig: dict, r_live: dict, win: str) -> str:
    """Tabela HTML: na telefonie chowa kolumnę z tickerem i pokazuje ticker pod nazwą funduszu."""
    e = html.escape
    rows = []
    for k in inst.index:
        row = inst.loc[k]
        tag = '<span class="gm-tag">wybrane</span>' if k == win else ""
        ticker = f"{e(row['Ticker Yahoo'])} ({e(row['Ticker XTB'])})"
        rows.append(
            f'<tr class="{"win" if k == win else ""}">'
            f'<td>{e(row["Klasa aktywów"])}{tag}<div class="fn">{e(row["Pełna nazwa"])}</div>'
            f'<div class="fn gm-show-sm">{ticker}</div></td>'
            f'<td class="gm-hide-sm">{ticker}</td>'
            f'<td class="num">{pct(r_sig[k])}</td><td class="num">{pct(r_live[k])}</td></tr>'
        )
    head = (
        '<tr><th>Aktywo</th><th class="gm-hide-sm">Ticker Yahoo (XTB)</th>'
        '<th class="num">12M, koniec miesiąca</th><th class="num">12M, dziś</th></tr>'
    )
    return f'<div class="gm-t-wrap"><table class="gm-t"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table></div>'


def instruments_tab() -> None:
    st.subheader("Instrumenty strategii")
    st.caption(
        "Ticker Yahoo służy do pobrania cen, ticker XTB mówi, co kupić na koncie. "
        "W XTB końcówka .UK oznacza giełdę w Londynie, a .DE giełdę Xetra. "
        "Ustawienia obowiązują do zamknięcia aplikacji."
    )
    ver = st.session_state.setdefault("ed_ver", 0)
    with st.form("inst_form"):
        edited = st.data_editor(
            st.session_state.inst,
            key=f"editor_{ver}",
            hide_index=True,
            use_container_width=True,
            disabled=["Klasa aktywów", "Pełna nazwa"],
            column_config={"Waluta": st.column_config.SelectboxColumn(options=["USD", "EUR", "GBP"], required=True)},
        )
        submitted = st.form_submit_button("Przelicz", type="primary")
    if submitted:
        st.session_state.inst = edited
    if st.button("Przywróć domyślne"):
        st.session_state.inst = default_df()
        st.session_state.ed_ver = ver + 1
        st.rerun()


def results_tab() -> None:
    inst: pd.DataFrame = st.session_state.inst
    try:
        prices, local, last_obs = load_prices(tuple(inst["Ticker Yahoo"]), tuple(inst["Waluta"]))
        if prices.empty:
            raise ValueError("Yahoo nie zwróciło żadnych cen (brak połączenia lub błędny ticker)")
        now = pd.Timestamp.now(tz="Europe/Warsaw").tz_localize(None)
        prices, local = drop_open_session(prices, now), drop_open_session(local, now)
        today = prices.index[-1]  # ostatnia zamknięta sesja
        eom = last_month_end(prices.index, now)
        r_sig, r_live = returns(prices, inst, eom), returns(prices, inst, today)
    except Exception as exc:  # brak sieci, zły ticker, pusta odpowiedź Yahoo
        st.error(f"Nie udało się pobrać lub przeliczyć danych z Yahoo Finance: {exc}")
        return

    bad = [inst.loc[k, "Klasa aktywów"] for k in inst.index if math.isnan(r_sig[k]) or math.isnan(r_live[k])]
    if bad:
        st.warning("Za krótka historia lub brak danych dla: " + ", ".join(bad) + ". Sprawdź tickery w zakładce Instrumenty.")
        return

    win_sig, steps_sig = decide(r_sig)
    win_live, _ = decide(r_live)

    def detail(k: str) -> str:
        row = inst.loc[k]
        return f"Fundusz: {row['Pełna nazwa']} · {row['Ticker Yahoo']} ({row['Ticker XTB']})"

    c1, c2 = st.columns([2, 1])
    c1.markdown(
        card("gm-hero", f"Wybór na kolejny miesiąc (sygnał z {eom:%d.%m.%Y})",
             inst.loc[win_sig, "Klasa aktywów"], True, r_sig[win_sig], detail(win_sig)),
        unsafe_allow_html=True,
    )
    c2.markdown(
        card("gm-side", f"Podgląd, niewiążący (zamknięcie {today:%d.%m.%Y})",
             inst.loc[win_live, "Klasa aktywów"], False, r_live[win_live], "Może zmienić się w trakcie miesiąca."),
        unsafe_allow_html=True,
    )

    st.subheader("Wyniki klas aktywów")
    st.markdown(results_table(inst, r_sig, r_live, win_sig), unsafe_allow_html=True)
    st.caption("Przeliczono do USD.")

    st.subheader("Wykres 12M")
    chart = pd.DataFrame(
        {"koniec miesiąca (sygnał)": [r_sig[k] for k in inst.index], "dziś (podgląd)": [r_live[k] for k in inst.index]},
        index=inst["Klasa aktywów"].values,
    )
    st.bar_chart(chart, horizontal=True, color=[ACCENT, "#3f5236"])

    st.subheader("Algorytm")
    legend = [f"// {ID[k]:<9}= {inst.loc[k, 'Pełna nazwa']}" for k in inst.index]
    header = ["r = {" + ", ".join(f"{ID[k]}:{r_sig[k]:.2f}" for k in inst.index) + "}  // zwrot 12M %, USD", ""]
    st.code("\n".join([*legend, "", *header, *steps_sig, "", f"=> SELECT {ID[win_sig]}"]), language="text")

    with st.expander("Szczegóły obliczeń (do porównania z Yahoo)"):
        audit = audit_table(prices, local, last_obs, inst, [("sygnał", eom), ("dziś", today)])
        st.dataframe(audit, hide_index=True, use_container_width=True)
        st.caption(
            "Ceny w walucie notowania, skorygowane o dywidendy (Adj Close). Zwrot w USD uwzględnia zmianę kursu "
            "między datą startu a końca. Okno 12M liczone od ostatniego zamknięcia na lub przed datą sprzed roku."
        )

    st.caption(
        f"Źródło danych: yfinance. Sygnał liczony z zamknięcia sesji {eom:%d.%m.%Y}, podgląd z ostatniej zamkniętej "
        f"sesji ({today:%d.%m.%Y}). Podgląd może różnić się o ułamek punktu od „1Y” na Yahoo, które startuje z innej daty. "
        "Wybór nie gwarantuje zysku, a jedynie emocje :P"
    )


def main() -> None:
    st.set_page_config(page_title="Gold Momentum", page_icon="🪙", layout="wide")
    st.markdown(CSS + CSS_EXTRA, unsafe_allow_html=True)
    if "inst" not in st.session_state:
        st.session_state.inst = default_df()

    st.title("Gold Momentum")
    st.caption("Gdzie płynie hajs")
    tab_res, tab_ins = st.tabs(["Wyniki", "Instrumenty"])
    with tab_ins:  # najpierw zapis ustawień, potem liczenie wyników
        instruments_tab()
    with tab_res:
        results_tab()


if __name__ == "__main__":
    main()
