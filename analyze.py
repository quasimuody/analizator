"""Codzienna analiza techniczna spółek z spolki.csv -> data.json. Materiał edukacyjny, nie doradztwo."""
import csv, io, json, datetime, urllib.request
import pandas as pd

def stooq(sym):
    url = f"https://stooq.com/q/d/l/?s={sym}&i=d"
    raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=10).read().decode()
    if not raw.startswith("Date"):
        raise ValueError("Stooq bez danych")
    return pd.read_csv(io.StringIO(raw), parse_dates=["Date"]).set_index("Date")

PRZYR = {"pl": ".WA", "de": ".DE", "fr": ".PA", "it": ".MI", "se": ".ST", "nl": ".AS"}

def yahoo(sym):
    import yfinance as yf
    baza, kraj = sym.rsplit(".", 1)
    t = baza.upper() + PRZYR.get(kraj, "")
    df = yf.Ticker(t).history(period="1y", auto_adjust=False)
    if df.empty:
        raise ValueError("Yahoo bez danych")
    df.index = df.index.tz_localize(None).normalize()
    return df

def pobierz(sym):
    for zrodlo in (stooq, yahoo):
        try:
            df = zrodlo(sym).tail(250)
            if len(df) >= 60:
                return df
        except Exception:
            pass
    raise ValueError("brak danych w Stooq i Yahoo")

def rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)

def analiza(df):
    c, v = df["Close"], df.get("Volume", pd.Series(0, index=df.index))
    sma20, sma50 = c.rolling(20).mean(), c.rolling(50).mean()
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    hist = macd - macd.ewm(span=9, adjust=False).mean()
    r = rsi(c)
    wol = v.iloc[-1] / v.rolling(20).mean().iloc[-1] if v.rolling(20).mean().iloc[-1] else 0
    cena, zm = c.iloc[-1], (c.iloc[-1] / c.iloc[-2] - 1) * 100
    pkt, opis = 0, []

    pkt += 1 if cena > sma50.iloc[-1] else -1
    opis.append("Cena jest %s średniej 50-dniowej." % ("powyżej" if cena > sma50.iloc[-1] else "poniżej"))
    pkt += 1 if sma20.iloc[-1] > sma50.iloc[-1] else -1
    opis.append("Średnia 20 dni leży %s średniej 50 dni, co wskazuje trend %s." % (
        ("nad", "wzrostowy") if sma20.iloc[-1] > sma50.iloc[-1] else ("pod", "spadkowy")))
    pkt += 1 if hist.iloc[-1] > 0 else -1
    opis.append("Histogram MACD jest %s i %s." % (
        "dodatni" if hist.iloc[-1] > 0 else "ujemny", "rośnie" if hist.iloc[-1] > hist.iloc[-2] else "maleje"))
    ri = r.iloc[-1]
    if ri > 70: opis.append(f"RSI {ri:.0f}: rynek jest wykupiony, rośnie ryzyko korekty."); pkt -= 1
    elif ri < 30: opis.append(f"RSI {ri:.0f}: rynek jest wyprzedany, możliwe odbicie."); pkt += 1
    else: opis.append(f"RSI {ri:.0f}: strefa neutralna.")

    # odbicie: dołek z 10 sesji był >=7% pod szczytem z 30 sesji, a od dołka cena urosła >=3%
    dolek, szczyt = c.tail(10).min(), c.tail(30).max()
    odbicie = None
    if dolek <= szczyt * 0.93 and cena >= dolek * 1.03:
        potw = [cena > sma20.iloc[-1], wol >= 1.2, hist.iloc[-1] > hist.iloc[-2]]
        odbicie = int(sum(bool(x) for x in potw))
        opis.append("Wykryto odbicie od dołka. Potwierdzenia (cena nad średnią 20, wolumen ≥ 1,2× normy, poprawa MACD): "
                    f"{odbicie} z 3. " + ("Odbicie wygląda na wiarygodne." if odbicie >= 2 else "Odbicie wygląda słabo i może być pułapką."))
    opis.append(f"Wolumen: {wol:.1f}× średniej z 20 sesji." if wol else "Brak danych o wolumenie.")

    scen = "wzrost" if pkt >= 2 else "spadek" if pkt <= -2 else "neutralnie"
    return dict(data=str(df.index[-1].date()), cena=round(float(cena), 2), zmiana=round(float(zm), 2),
                rsi=round(float(ri), 1), pkt=pkt, scenariusz=scen, odbicie=odbicie, opis=" ".join(opis))

def licz(w):
    rek = dict(nazwa=w["nazwa"], symbol=w["symbol"], sprawdz=bool(w["sprawdz"] == "?"))
    try:
        if not w["symbol"]: raise ValueError("brak publicznych notowań")
        rek.update(analiza(pobierz(w["symbol"])))
    except Exception as e:
        rek.update(blad=str(e))
    print(rek["nazwa"], "->", rek.get("blad", "ok"), flush=True)
    return rek

from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(max_workers=8) as pula:
    wyniki = list(pula.map(licz, list(csv.DictReader(open("spolki.csv", encoding="utf-8")))))
json.dump(dict(aktualizacja=datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), spolki=wyniki),
          open("data.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
print(sum("blad" in r for r in wyniki), "spółek bez danych z", len(wyniki))
