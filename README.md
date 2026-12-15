# Gold Momentum

Mała aplikacja Streamlit: **gdzie płynie hajs**. Raz w miesiącu wybiera jedną klasę aktywów
(akcje, złoto albo obligacje) na podstawie stóp zwrotu z ostatnich 12 miesięcy.
Dane z Yahoo Finance (yfinance), wszystko przeliczone do USD.

## Uruchomienie lokalnie

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Wdrożenie (za darmo)

1. Wrzuć repo na GitHub.
2. Wejdź na https://share.streamlit.io, wskaż repo i plik `app.py`.
3. Po każdym pushu aplikacja aktualizuje się sama.

## Algorytm

Wszystkie porównania na stopie zwrotu z 12 miesięcy w USD, ostre (`>`):

```
[1] CSPX > GOLD && CSPX > BND_1_3     TAK -> akcje, NIE -> złoto
AKCJE   [2] CSPX > XUSE && CSPX > EMIM   TAK -> CSPX
        [3] XUSE > EMIM ? XUSE : EMIM    (remis -> EMIM)
ZŁOTO   [2] GOLD > BND_1_3               TAK -> GOLD, NIE -> obligacje
OBLIG.  [3] BND_7_10 > BND_1_3 ? BND_7_10 : BND_1_3
```

- **Sygnał** liczy się z zamknięcia ostatniej sesji poprzedniego miesiąca i tylko on jest wiążący.
- **Podgląd dzienny** (zamknięcie ostatniej dostępnej sesji) może zmienić się w trakcie miesiąca.
- Funkcja `decide()` w `app.py` jest czysta (słownik zwrotów na wejściu, wybór na wyjściu).

## Instrumenty

Domyślne fundusze (zakładka „Instrumenty” pozwala je zmienić do zamknięcia aplikacji):

| Klasa | Ticker Yahoo (ticker XTB) |
|---|---|
| Akcje USA | CSPX.L (CSPX.UK) |
| Akcje rozwinięte poza USA | XUSE.AS (IXUA.DE) |
| Rynki wschodzące | EIMI.L (EIMI.UK) |
| Złoto | 4GLD.DE (4GLD.DE), notowane w EUR, przeliczane kursem `EURUSD=X` |
| Obligacje USA 7–10 lat | CBU0.L (CBU0.UK) |
| Obligacje USA 1–3 mies. | ZPR1.DE (ZPR1.DE) |

Zmiana domyślnych wartości na stałe: edytuj listę `DEFAULTS` na górze `app.py`.
Dostępność instrumentów i tickery XTB warto sprawdzić w aplikacji XTB przed zakupem.

## Testy

```bash
pip install pytest
pytest
```

Testy obejmują drzewo decyzyjne (w tym remisy), liczenie zwrotów i cały interfejs na sztucznych cenach.

## Uwagi

- Yahoo Finance to nieoficjalne źródło: zdarzają się opóźnienia, braki i zmiany w API.
- Fundusz XUSE ma historię od stycznia 2025, więc zwrot 12M jest dostępny dopiero od początku 2026.
- To narzędzie informacyjne, nie rekomendacja inwestycyjna. Wybór nie gwarantuje zysku.
