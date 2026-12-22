"""NSE bhavcopy files: both formats, holidays, failures, and never fetching a day twice."""

import io
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx

from backend.core.database import session_scope
from backend.core.models import DailyBar, PriceHistoryDay
from backend.market_data.history import (
    FAILED,
    IMPORTED,
    NO_TRADING,
    HistoryImporter,
    bars_for,
    coverage,
    days_to_fetch,
    parse,
    published_through,
    url_for,
)

OLD_CSV = """SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,
1018GS2026,GS,118,118,118,118,118,116,648,76464,02-JAN-2023,4,IN0020010081,
SBIN,EQ,605,612.5,601,610.2,610,604,1500000,9e8,02-JAN-2023,9000,INE062A01020,
ABC,BE,10,11,9.5,10.5,10.5,10,2000,21000,02-JAN-2023,40,INE000000001,
"""

NEW_CSV = """TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,FininstrmActlXpryDt,StrkPric,OptnTp,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4
2026-12-18,2026-12-18,CM,NSE,STK,19078,IN0020200104,SGBJUN28,GB,,,,,GOLDBONDS,12420,12460,12395,12398.18,12410,12445.45,,12398.78,,,175,2171065.6,30,F1,1,,,,,
2026-12-18,2026-12-18,CM,NSE,STK,3045,INE062A01020,SBIN,EQ,,,,,STATE BANK,980,991,975.5,988.4,988,979,7000000,6.9e9,90000,F1,1,,,,,,,
"""


def _zip(name: str, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, text)
    return buf.getvalue()


def test_urls_switch_format_on_8_july_2024():
    assert url_for(date(2023, 1, 2)).endswith("/EQUITIES/2023/JAN/cm02JAN2023bhav.csv.zip")
    assert url_for(date(2024, 7, 5)).startswith("https://archives.nseindia.com/")
    assert url_for(date(2024, 7, 8)).endswith("BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip")


def test_old_format_keeps_only_stocks():
    bars = {b.symbol: b for b in parse(_zip("cm02JAN2023bhav.csv", OLD_CSV), date(2023, 1, 2))}
    assert set(bars) == {"SBIN", "ABC"}  # the government bond (series GS) is dropped
    assert bars["SBIN"].close == Decimal("610.2") and bars["SBIN"].volume == 1_500_000


def test_new_format_keeps_only_stocks():
    [sbin] = parse(_zip("BhavCopy.csv", NEW_CSV), date(2026, 12, 18))
    assert (sbin.symbol, sbin.open, sbin.high, sbin.low, sbin.close) == (
        "SBIN", Decimal("980"), Decimal("991"), Decimal("975.5"), Decimal("988.4"))


def test_the_days_file_counts_as_published_only_in_the_evening():
    afternoon = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)  # 15:30 IST
    evening = datetime(2026, 12, 18, 13, 30, tzinfo=UTC)  # 19:00 IST
    assert published_through(afternoon) == date(2026, 12, 17)
    assert published_through(evening) == date(2026, 12, 18)


def _nse(files: dict[str, bytes | int], seen: list[str]) -> httpx.Client:
    """A fake NSE: a URL maps to file bytes, or to an HTTP status."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        body = files.get(url, 404)
        return httpx.Response(body, content=b"") if isinstance(body, int) else httpx.Response(200, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_import_stores_days_and_records_holidays_and_failures(session_factory):
    mon, tue, wed = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)
    seen: list[str] = []
    http = _nse({url_for(mon): _zip("a.csv", NEW_CSV), url_for(wed): 503}, seen)
    importer = HistoryImporter(session_factory, http, sleep=lambda _: None)

    assert importer.start(mon, date(2026, 12, 20), wait=True)  # Mon-Sun: 5 weekdays fetched
    assert len(seen) == 5 and importer.job.done == 5 and importer.job.failed == 1
    with session_scope(session_factory) as s:
        status = {r.trading_date: r.status for r in s.query(PriceHistoryDay)}
        assert status[mon.isoformat()] == IMPORTED and status[wed.isoformat()] == FAILED
        assert status[tue.isoformat()] == NO_TRADING
        [bar] = bars_for(s, "sbin")
        assert bar.trading_date == mon.isoformat() and bar.close == Decimal("988.4")


def test_a_second_import_fetches_only_what_is_missing(session_factory):
    seen: list[str] = []
    http = _nse({url_for(date(2026, 12, 14)): _zip("a.csv", NEW_CSV)}, seen)
    importer = HistoryImporter(session_factory, http, sleep=lambda _: None)
    importer.start(date(2026, 12, 14), date(2026, 12, 14), wait=True)
    importer.start(date(2026, 12, 14), date(2026, 12, 14), wait=True)
    assert len(seen) == 1
    with session_scope(session_factory) as s:
        assert s.query(DailyBar).count() == 1
        assert coverage(s) == {"first_date": "2026-12-14", "last_date": "2026-12-14", "trading_days": 1,
                               "failed_days": 0, "stocks": 1}


def test_a_recent_no_trading_answer_is_checked_again(session_factory):
    day = date(2026, 12, 18)
    with session_scope(session_factory) as s:
        s.add(PriceHistoryDay(trading_date=day.isoformat(), status=NO_TRADING, rows=0,
                              fetched_at=datetime(2026, 12, 18, 13, 0, tzinfo=UTC)))
    with session_scope(session_factory) as s:
        assert days_to_fetch(s, day, day) == [day]  # NSE may just have been late that evening
        s.get(PriceHistoryDay, day.isoformat()).fetched_at += timedelta(days=3)
    with session_scope(session_factory) as s:
        assert days_to_fetch(s, day, day) == []  # asked again days later: really a holiday


def test_catch_up_waits_for_a_first_import(session_factory):
    seen: list[str] = []
    importer = HistoryImporter(session_factory, _nse({}, seen), sleep=lambda _: None)
    assert importer.catch_up() is False and seen == []


def test_stopping_keeps_what_was_fetched(session_factory):
    seen: list[str] = []
    importer = HistoryImporter(session_factory, _nse({}, seen), sleep=lambda _: importer.stop())
    importer.start(date(2026, 12, 14), date(2026, 12, 18), wait=True)
    assert len(seen) == 1 and importer.job.done == 1 and "Stopped" in importer.job.message


def test_history_api_imports_in_the_background_and_serves_bars(authed, runtime):
    import time

    from backend.market_data import history

    seen: list[str] = []
    runtime.http = _nse({}, seen)  # every day 404s: no trading, nothing stored
    history.PAUSE_SECONDS, pause = 0, history.PAUSE_SECONDS
    try:
        assert authed.post("/api/v1/history/import", json={"years": 0}).status_code == 422
        r = authed.post("/api/v1/history/import", json={"years": 1})
        assert r.status_code == 202 and r.json()["job"]["total"] > 250
        for _ in range(200):
            if not authed.get("/api/v1/history").json()["job"]["running"]:
                break
            time.sleep(0.05)
        body = authed.get("/api/v1/history").json()
        assert body["job"]["done"] == body["job"]["total"] == len(seen) and body["trading_days"] == 0
    finally:
        history.PAUSE_SECONDS = pause
    with session_scope(runtime.session_factory) as s:
        s.add(DailyBar(exchange="NSE", symbol="SBIN", trading_date="2026-12-18", open=Decimal(1), high=Decimal(2),
                       low=Decimal(1), close=Decimal(2), volume=5))
    [bar] = authed.get("/api/v1/history/bars", params={"symbol": "sbin"}).json()
    assert bar["date"] == "2026-12-18" and bar["volume"] == 5
    authed.headers.pop("Authorization")
    authed.cookies.clear()
    assert authed.get("/api/v1/history").status_code == 401
