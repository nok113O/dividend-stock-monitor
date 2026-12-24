from __future__ import annotations
import time
from datetime import datetime, timedelta, timezone
from typing import Any
import requests

class MarketDataError(RuntimeError):
    pass

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_JST = timezone(timedelta(hours=9))

_session: requests.Session | None = None
_crumb: str | None = None
# 429(アクセス過多)を受けたら一定時間は問い合わせを止める。止めないと全銘柄分の再試行で制限が長引く。
_COOLDOWN_SECONDS = 180
_blocked_until = 0.0

def _session_and_crumb(refresh: bool = False) -> tuple[requests.Session, str]:
    global _session, _crumb
    if _session is None:
        _session = requests.Session()
        _session.headers.update({"User-Agent": _UA})
        _session.get("https://fc.yahoo.com", timeout=15)
    if _crumb is None or refresh:
        resp = _session.get(
            "https://query2.finance.yahoo.com/v1/test/getcrumb", timeout=15
        )
        resp.raise_for_status()
        _crumb = resp.text.strip()
    return _session, _crumb

def _raw(block: dict, key: str) -> Any:
    value = block.get(key)
    return value.get("raw") if isinstance(value, dict) else value

def _empty_result() -> dict[str, Any]:
    return {
        "price": None,
        "price_date": None,
        "change": None,
        "change_pct": None,
        "trailing_pe": None,
        "price_to_book": None,
        "roe": None,
        "roa": None,
        "equity_ratio": None,
        "market_cap": None,
        "dividend_rate": None,
        "dividend_yield": None,
    }

def _quote_summary_data(code: str) -> dict[str, Any]:
    """Yahoo! FinanceのquoteSummaryを直接呼び出して現在値を取得する。

    yfinanceパッケージ(curl_cffiでブラウザTLSを偽装する)はTLSを再終端する
    プロキシ環境下で接続が切れることがあるため、素のrequestsで
    cookie/crumb認証フローを踏んで同じエンドポイントを呼び出している。
    """
    global _blocked_until
    result = _empty_result()
    symbol = f"{code}.T"
    if time.time() < _blocked_until:
        return result

    for attempt in range(2):
        try:
            session, crumb = _session_and_crumb(refresh=(attempt == 1))
            resp = session.get(
                f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{symbol}",
                params={
                    "modules": "summaryDetail,defaultKeyStatistics,financialData,price",
                    "crumb": crumb,
                },
                timeout=15,
            )
            if resp.status_code == 401 and attempt == 0:
                continue
            resp.raise_for_status()
            payload = resp.json().get("quoteSummary", {}).get("result") or []
            if not payload:
                return result
            data = payload[0]
            summary = data.get("summaryDetail", {})
            stats = data.get("defaultKeyStatistics", {})
            financial = data.get("financialData", {})
            price_block = data.get("price", {})

            price = _raw(financial, "currentPrice") or _raw(price_block, "regularMarketPrice")
            market_time = _raw(price_block, "regularMarketTime")
            price_date = (
                datetime.fromtimestamp(market_time, tz=_JST).strftime("%Y-%m-%d %H:%M")
                if market_time
                else None
            )

            result.update({
                "price": float(price) if price is not None else None,
                "price_date": price_date,
                "change": _raw(price_block, "regularMarketChange"),
                "change_pct": _raw(price_block, "regularMarketChangePercent"),
                "trailing_pe": _raw(summary, "trailingPE"),
                "price_to_book": _raw(stats, "priceToBook"),
                "roe": _raw(financial, "returnOnEquity"),
                "roa": _raw(financial, "returnOnAssets"),
                "market_cap": _raw(summary, "marketCap"),
                "dividend_rate": _raw(summary, "dividendRate"),
                "dividend_yield": _raw(summary, "dividendYield"),
            })
            return result
        except requests.RequestException as exc:
            if getattr(getattr(exc, "response", None), "status_code", None) == 429:
                _blocked_until = time.time() + _COOLDOWN_SECONDS
                return result
            if attempt == 1:
                return result
    return result


def _chart_price(code: str) -> dict[str, Any]:
    """quoteSummary(crumb認証が必要)が使えない時のため、認証不要のチャートAPIから株価だけ取る。"""
    result = _empty_result()
    try:
        resp = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.T",
            params={"range": "5d", "interval": "1d"},
            headers={"User-Agent": _UA},
            timeout=15,
        )
        resp.raise_for_status()
        chart = resp.json()["chart"]["result"][0]
        meta = chart["meta"]
        price = meta.get("regularMarketPrice")
        market_time = meta.get("regularMarketTime")
        if price is None or not market_time:
            return result
        stamps = chart.get("timestamp") or []
        closes = chart["indicators"]["quote"][0].get("close") or []
        bars = [(t, c) for t, c in zip(stamps, closes) if c is not None]
        day = datetime.fromtimestamp(market_time, tz=_JST).date()
        # 直近の足が当日分なら前日終値はその1本前、当日分がまだ無ければ直近の足が前日終値。
        if len(bars) >= 2 and datetime.fromtimestamp(bars[-1][0], tz=_JST).date() == day:
            prev = bars[-2][1]
        elif bars and datetime.fromtimestamp(bars[-1][0], tz=_JST).date() != day:
            prev = bars[-1][1]
        else:
            prev = None
        result.update({
            "price": float(price),
            "price_date": datetime.fromtimestamp(market_time, tz=_JST).strftime("%Y-%m-%d %H:%M"),
            "change": float(price) - float(prev) if prev else None,
            "change_pct": (float(price) - float(prev)) / float(prev) if prev else None,
        })
    except (requests.RequestException, KeyError, IndexError, ValueError, TypeError):
        pass
    return result


def current_market_data(code: str) -> dict[str, Any]:
    result = _quote_summary_data(code)
    if result.get("price") is None:
        chart = _chart_price(code)
        if chart.get("price") is not None:
            result.update({k: chart[k] for k in ("price", "price_date", "change", "change_pct")})
    return result
