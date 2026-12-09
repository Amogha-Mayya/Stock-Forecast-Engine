"""Download, validate and store prices. Safe to rerun: each run re-downloads the full
history and atomically replaces the stored file, so the result does not depend on
how many times it ran or where a previous run stopped."""

from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from nifty.config import Settings, resolve
from nifty.data import calendar
from nifty.data.provider import PriceProvider
from nifty.data.store import write_prices
from nifty.data.universe import stock_tickers, survivorship_label
from nifty.data.validate import Issue, clean_frame, load_events, validate_frame
from nifty.runinfo import run_metadata, write_json

log = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
# NSE closes at 15:30 IST; Yahoo's daily bar settles a little later.
BAR_FINAL_AFTER_IST = time(16, 30)


def last_complete_session(now_utc: datetime) -> date:
    """Latest NSE session whose daily bar is final at ``now_utc``."""
    now_ist = now_utc.astimezone(IST)
    today = now_ist.date()
    if calendar.is_session(today) and now_ist.time() >= BAR_FINAL_AFTER_IST:
        return today
    return calendar.previous_session(today)


def all_tickers(settings: Settings) -> list[str]:
    d = settings.data
    return [
        *stock_tickers(resolve(d.membership_file)),
        d.index_symbol,
        d.vix_symbol,
        *d.benchmark_symbols,
    ]


def run_ingest(
    settings: Settings,
    provider: PriceProvider,
    now_utc: datetime | None = None,
    tickers: list[str] | None = None,
) -> dict[str, Any]:
    now_utc = now_utc or datetime.now(UTC)
    end = last_complete_session(now_utc)
    start = settings.data.history_start
    sessions = calendar.sessions(start, end)
    tickers = tickers or all_tickers(settings)
    raw_dir = resolve(settings.data.raw_dir)

    events = load_events(resolve(settings.data.events_file))
    frames = provider.fetch(tickers, start, end)
    missing = [t for t in tickers if t not in frames]
    issues: list[Issue] = []
    summary: dict[str, dict[str, Any]] = {}
    for ticker, df in frames.items():
        df = df[df.index <= pd.Timestamp(end)]  # drop any partial bar for today
        found = validate_frame(
            ticker,
            df,
            sessions,
            settings.data.max_unexplained_move,
            settings.data.max_unchanged_days,
            events,
            settings.data.vix_symbol,
        )
        issues += found
        clean = clean_frame(ticker, df, sessions, events)
        if clean.empty:
            missing.append(ticker)
            continue
        write_prices(raw_dir, ticker, clean)
        summary[ticker] = {
            "rows": len(clean),
            "first": str(clean.index.min().date()),
            "last": str(clean.index.max().date()),
            "issues": len(found),
        }

    report = run_metadata(
        settings,
        provider=provider.name,
        data_end=str(end),
        universe_label=survivorship_label(resolve(settings.data.membership_file)),
        requested=len(tickers),
        stored=len(summary),
        missing_symbols=sorted(missing),
        issue_counts=dict(Counter(i.check for i in issues)),
        tickers=summary,
        issues=[i.to_dict() for i in issues],
    )
    reports = resolve(settings.data.reports_dir)
    write_json(reports / "data_quality.json", report)
    (reports / "data_quality.md").write_text(render_markdown(report), encoding="utf-8")
    return report


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Data-quality report",
        "",
        f"- Created (UTC): {report['created_utc']}  ",
        f"- Git commit: `{report['git_commit']}`  ",
        f"- Provider: {report['provider']}; data through {report['data_end']}  ",
        f"- Universe: {report['universe_label']}  ",
        f"- Tickers stored: {report['stored']} of {report['requested']}",
        "",
        "## Missing symbols",
        "",
        ", ".join(report["missing_symbols"]) or "None.",
        "",
        "## Issue counts",
        "",
        "| check | count |",
        "|---|---|",
    ]
    lines += [f"| {k} | {v} |" for k, v in sorted(report["issue_counts"].items())] or [
        "| none | 0 |"
    ]
    big = [i for i in report["issues"] if i["check"] == "large_move"]
    lines += ["", "Reviewed event days and dropped bars are listed in `config/data_events.csv`."]
    lines += ["", "## Unexplained moves over the threshold", ""]
    if big:
        lines += ["| ticker | date | detail |", "|---|---|---|"]
        lines += [f"| {i['ticker']} | {i['date']} | {i['detail']} |" for i in big]
    else:
        lines.append("None.")
    lines += ["", "## Per-ticker coverage", "", "| ticker | first | last | rows | issues |"]
    lines.append("|---|---|---|---|---|")
    for t, s in sorted(report["tickers"].items()):
        lines.append(f"| {t} | {s['first']} | {s['last']} | {s['rows']} | {s['issues']} |")
    return "\n".join(lines) + "\n"


def write_path(settings: Settings) -> Path:
    return resolve(settings.data.raw_dir)
