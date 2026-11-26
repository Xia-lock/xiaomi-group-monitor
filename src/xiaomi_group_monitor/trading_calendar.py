"""Source-verified HK cash-market holidays; other years use explicit weekday fallback.

This is a calendar correction, not a score-formula change or historical re-score.
16:10 HKT is a conservative data-completion checkpoint, including half-day sessions;
it is not the exchange's actual closing print time. Unscheduled closures are not modeled.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo


HK = ZoneInfo("Asia/Hong_Kong")
HK_CLOSE_CHECKPOINT = dt.time(16, 10)
HK_CALENDAR_REVISION = "hk-2026-official-v1"
HK_CALENDAR_SOURCES = (
    "https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/ce_SEHK_CT_075_2025.pdf",
    "https://www.info.gov.hk/gia/general/202505/16/P2025051300353.htm",
)
US = ZoneInfo("America/New_York")
US_CALENDAR_REVISION = "us-2026-official-v1"
US_CALENDAR_SOURCES = (
    "https://www.nyse.com/markets/hours-calendars",
    "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule",
)
# NYSE and Nasdaq 2026 cash-equity schedules, checked 2026-11-27.
US_HOLIDAYS_2026 = {
    dt.date(2026, 1, 1): "New Year's Day",
    dt.date(2026, 1, 19): "Martin Luther King Jr. Day",
    dt.date(2026, 2, 16): "Washington's Birthday",
    dt.date(2026, 4, 3): "Good Friday",
    dt.date(2026, 5, 25): "Memorial Day",
    dt.date(2026, 6, 19): "Juneteenth",
    dt.date(2026, 7, 3): "Independence Day (observed)",
    dt.date(2026, 9, 7): "Labor Day",
    dt.date(2026, 11, 26): "Thanksgiving Day",
    dt.date(2026, 12, 25): "Christmas Day",
}
US_EARLY_CLOSE_2026 = {dt.date(2026, 11, 27), dt.date(2026, 12, 24)}
# HKEX CT/075/25 lists the 14 weekday closures. GovHK additionally names the
# three Saturday public holidays below; all weekends are already non-trading.
HK_HOLIDAYS_2026 = {
    dt.date(2026, 1, 1): "元旦",
    dt.date(2026, 2, 17): "农历年初一",
    dt.date(2026, 2, 18): "农历年初二",
    dt.date(2026, 2, 19): "农历年初三",
    dt.date(2026, 4, 3): "耶稣受难节",
    dt.date(2026, 4, 4): "耶稣受难节翌日",
    dt.date(2026, 4, 6): "清明节翌日",
    dt.date(2026, 4, 7): "复活节星期一翌日",
    dt.date(2026, 5, 1): "劳动节",
    dt.date(2026, 5, 25): "佛诞翌日",
    dt.date(2026, 6, 19): "端午节",
    dt.date(2026, 7, 1): "香港特别行政区成立纪念日",
    dt.date(2026, 9, 26): "中秋节翌日",
    dt.date(2026, 10, 1): "国庆节",
    dt.date(2026, 10, 19): "重阳节翌日",
    dt.date(2026, 12, 25): "圣诞节",
    dt.date(2026, 12, 26): "圣诞节后第一个周日",
}


def hk_holiday_name(day: dt.date) -> str | None:
    return HK_HOLIDAYS_2026.get(day)


def is_hk_trading_day(day: dt.date) -> bool:
    """Scheduled session; unknown years deliberately retain weekday-only behavior."""
    return day.weekday() < 5 and day not in HK_HOLIDAYS_2026


def hk_completed_session(as_of: dt.datetime | None = None) -> dt.date:
    instant = as_of or dt.datetime.now(dt.timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=dt.timezone.utc)
    local = instant.astimezone(HK)
    day = local.date()
    if local.time() < HK_CLOSE_CHECKPOINT:
        day -= dt.timedelta(days=1)
    while not is_hk_trading_day(day):
        day -= dt.timedelta(days=1)
    return day


def next_hk_trading_day(day: dt.date) -> dt.date:
    day += dt.timedelta(days=1)
    while not is_hk_trading_day(day):
        day += dt.timedelta(days=1)
    return day


def hk_sessions_between(start: dt.date, end: dt.date) -> list[dt.date]:
    """Scheduled sessions in (start, end], using the same bounded calendar."""
    days = []
    day = start + dt.timedelta(days=1)
    while day <= end:
        if is_hk_trading_day(day):
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def hk_calendar_metadata(*days: dt.date) -> dict:
    years = sorted({day.year for day in days})
    uncovered = [year for year in years if year != 2026]
    note = ("港股2026年周末及法定休市日已按HKEX CT/075/25和香港政府公告核验；"
            "完整收盘统一保守采用16:10 HKT，半日市也不提前，未覆盖临时停市。")
    if uncovered:
        note += f" {','.join(map(str, uncovered))}年假日日历未覆盖，仅沿用周末规则，不表示已核实交易日。"
    else:
        note += " 2026年以外假日日历未覆盖，届时仅沿用周末规则。"
    return {"revision": HK_CALENDAR_REVISION, "verified_years": [2026],
            "requested_years": years, "uncovered_years": uncovered,
            "coverage": "weekday_fallback" if uncovered else "verified_holidays",
            "verified_at": "2026-10-19", "source_urls": list(HK_CALENDAR_SOURCES), "note": note}


def is_us_trading_day(day: dt.date) -> bool:
    """Verified 2026 cash-equity calendar; other years explicitly use weekdays."""
    return day.weekday() < 5 and day not in US_HOLIDAYS_2026


def us_completed_session(as_of: dt.datetime | None = None) -> dt.date:
    instant = as_of or dt.datetime.now(dt.timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=dt.timezone.utc)
    local = instant.astimezone(US)
    day = local.date()
    # Ten minutes allow the closing print to settle; 13:10 on verified half-days.
    checkpoint = dt.time(13, 10) if day in US_EARLY_CLOSE_2026 else dt.time(16, 10)
    if local.time() < checkpoint:
        day -= dt.timedelta(days=1)
    while not is_us_trading_day(day):
        day -= dt.timedelta(days=1)
    return day


def us_sessions_between(start: dt.date, end: dt.date) -> list[dt.date]:
    days = []
    day = start + dt.timedelta(days=1)
    while day <= end:
        if is_us_trading_day(day):
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def us_calendar_metadata(*days: dt.date) -> dict:
    years = sorted({day.year for day in days})
    uncovered = [year for year in years if year != 2026]
    note = ("美股2026年现金股票休市与半日市按NYSE/Nasdaq官方日历核验；"
            "完整收盘保守采用纽约16:10，11/27及12/24半日市采用13:10；未覆盖临时停市。")
    if uncovered:
        note += f" {','.join(map(str, uncovered))}年美股假日日历未覆盖，仅沿用周末规则，不表示已核实交易日。"
    else:
        note += " 2026年以外美股假日日历未覆盖，届时仅沿用周末规则。"
    return {"revision": US_CALENDAR_REVISION, "verified_years": [2026],
            "requested_years": years, "uncovered_years": uncovered,
            "coverage": "weekday_fallback" if uncovered else "verified_holidays",
            "verified_at": "2026-11-27", "source_urls": list(US_CALENDAR_SOURCES), "note": note}
