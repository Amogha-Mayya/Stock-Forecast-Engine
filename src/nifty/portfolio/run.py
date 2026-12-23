"""Phase 7: paper portfolio vs equal weight and NIFTYBEES, after costs, plus crash tests."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from nifty.config import Settings, resolve
from nifty.data.universe import stock_tickers, survivorship_label
from nifty.features.returns import load_panel
from nifty.portfolio.backtest import (
    buy_and_hold,
    metrics,
    simple_returns_marked,
    simulate,
    weekly_signal_days,
)
from nifty.portfolio.optimiser import min_cvar_weights
from nifty.portfolio.stress import monte_carlo_summary, replay_weights, window_stats
from nifty.runinfo import run_metadata, write_json

LOOKBACK = 252
CRASH = ("2020-02-01", "2020-03-31")


MIN_VALID_SHARE = 0.95


def eligible(scen_returns: pd.DataFrame, t: pd.Timestamp, prices: pd.DataFrame) -> list[str]:
    """Stocks with at least 95 % valid returns in the year ending at t and a price on t.

    Not 100 %: a market-wide data hole (e.g. a day Yahoo has no bars at all) would
    otherwise make every stock ineligible for a whole year."""
    window = scen_returns.loc[:t].tail(LOOKBACK)
    if len(window) < LOOKBACK:
        return []
    ok = pd.Series((window.notna().mean() >= MIN_VALID_SHARE) & prices.loc[t].notna())
    return [str(c) for c in ok.index[ok.to_numpy(bool)]]


def scenarios(scen_returns: pd.DataFrame, t: pd.Timestamp, names: list[str]) -> np.ndarray:
    """Last year's returns for ``names``; days where any of them is missing are dropped
    (never filled)."""
    return scen_returns.loc[:t, names].tail(LOOKBACK).dropna().to_numpy()


def simulate_strategies(
    s: Settings, end: date
) -> tuple[dict[str, Any], pd.DataFrame, pd.Timestamp]:
    """All three strategies from the first common invested day through ``end``."""
    p = s.portfolio
    raw = resolve(s.data.raw_dir)
    tickers = stock_tickers(resolve(s.data.membership_file))
    bench = s.data.benchmark_symbols[0]
    prices = load_panel(raw, tickers, s.data.history_start, end)
    bench_px = load_panel(raw, [bench], s.data.history_start, end)[bench]
    pnl_returns = simple_returns_marked(prices)
    scen = prices / prices.shift(1) - 1  # NaN across gaps: scenarios never see filled prices
    signals = weekly_signal_days(pd.DatetimeIndex(prices.index))
    start = prices.index[LOOKBACK + 1]

    def w_cvar(t: pd.Timestamp) -> pd.Series | None:
        names = eligible(scen, t, prices)
        if len(names) * p.max_weight < 1 - 1e-9:
            return None
        scen_arr = scenarios(scen, t, names)
        if len(scen_arr) < 2:
            return None
        return pd.Series(min_cvar_weights(scen_arr, p.max_weight), index=names)

    def w_equal(t: pd.Timestamp) -> pd.Series | None:
        names = eligible(scen, t, prices)
        return pd.Series(1 / len(names), index=names) if names else None

    sims = {
        "min_cvar": simulate(pnl_returns, signals, w_cvar, p.capital_inr, p.cost_per_side, start),
        "equal_weight": simulate(
            pnl_returns, signals, w_equal, p.capital_inr, p.cost_per_side, start
        ),
    }
    # common start: the first day both strategies are invested
    first = max(sim.weights.index.min() for sim in sims.values())
    bench_r = simple_returns_marked(bench_px.to_frame())[bench].loc[first:]
    sims = {k: _rebase(v, first, p.capital_inr) for k, v in sims.items()}
    sims["niftybees"] = buy_and_hold(bench_r, p.capital_inr, p.cost_per_side)
    return sims, pnl_returns, first


def run_portfolio_backtest(s: Settings) -> dict[str, Any]:
    p = s.portfolio
    raw = resolve(s.data.raw_dir)
    bench = s.data.benchmark_symbols[0]
    sims, pnl_returns, first = simulate_strategies(s, s.development_end)
    table = {k: metrics(v, p.capital_inr) for k, v in sims.items()}
    daily = pd.DataFrame({k: v.daily_return for k, v in sims.items()}).dropna()
    mc = monte_carlo_summary(daily, seed=s.project.random_seed)
    latest = sims["min_cvar"].weights.iloc[-1]
    latest = latest[latest > 0]
    crash = {
        "path_during_crash": {k: window_stats(v.daily_return, *CRASH) for k, v in sims.items()},
        "latest_min_cvar_weights_replayed": replay_weights(latest, pnl_returns, *CRASH),
        "equal_weight_replayed": replay_weights(
            pd.Series(1 / len(latest.index), index=latest.index), pnl_returns, *CRASH
        ),
        "latest_weights_date": str(sims["min_cvar"].weights.index[-1].date()),
    }
    reports = resolve(s.data.reports_dir)
    bt = raw.parent / "backtest"
    bt.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({k: v.nav for k, v in sims.items()}).to_parquet(bt / "portfolio_nav.parquet")
    chart = _chart(sims, reports / "portfolio.png")
    rep = run_metadata(
        s,
        phase=7,
        universe_label=survivorship_label(resolve(s.data.membership_file)),
        period="development only (final test window excluded)",
        first_day=str(first.date()),
        last_day=str(daily.index.max().date()),
        rules={
            "capital_inr": p.capital_inr,
            "long_only": True,
            "max_weight": p.max_weight,
            "rebalance": "signal at last close of each week, filled at next session's close",
            "cost_per_side": p.cost_per_side,
            "optimiser": "min CVaR(95%) on 252 days of returns + 10 x Ledoit-Wolf variance ridge",
            "benchmark": f"{bench} buy-and-hold (Yahoo adjusted close, dividends included)",
            "sharpe": "risk-free rate 0",
        },
        table=table,
        monte_carlo={
            "method": "circular block bootstrap, 20-day blocks, 5000 one-year paths",
            **mc,
        },
        crash_2020=crash,
        latest_weights={k: float(v) for k, v in latest.sort_values(ascending=False).items()},
        chart=chart.name,
    )
    write_json(reports / "portfolio.json", rep)
    (reports / "portfolio.md").write_text(render(rep), encoding="utf-8")
    return rep


def _rebase(sim: Any, first: pd.Timestamp, capital: float) -> Any:
    """Start every strategy from the same day and the same rupees."""
    r = sim.daily_return.loc[first:].copy()
    sim.daily_return = r
    sim.nav = capital * (1 + r).cumprod()
    sim.turnover = sim.turnover.loc[first:]
    sim.costs = sim.costs.loc[first:]
    return sim


def _chart(sims: dict[str, Any], path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = {"min_cvar": "#2e6f95", "equal_weight": "#e0a458", "niftybees": "#6c757d"}
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6.5), sharex=True, height_ratios=[2, 1])
    for k, v in sims.items():
        a1.plot(v.nav.index, v.nav / 1e5, label=k, color=colors[k], lw=1.3)
        a2.plot(v.nav.index, (v.nav / v.nav.cummax() - 1) * 100, color=colors[k], lw=1)
    a1.set_yscale("log")
    a1.set_ylabel("value (Rs lakh, log)")
    a1.legend(frameon=False)
    a1.set_title("Paper portfolio after 0.20% costs per side (virtual money)")
    a2.set_ylabel("drawdown %")
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Survivorship-biased backtest, development period", fontsize=9, color="#555")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def pct(x: float) -> str:
    return f"{x:.1%}"


def render(rep: dict[str, Any]) -> str:
    t = rep["table"]
    names = list(t)
    rows: list[tuple[str, Callable[[dict[str, float]], str]]] = [
        ("Final value (Rs)", lambda m: f"{m['final_value_inr']:,.0f}"),
        ("CAGR", lambda m: pct(m["cagr"])),
        ("Volatility (ann.)", lambda m: pct(m["volatility"])),
        ("Sharpe (rf 0)", lambda m: f"{m['sharpe_rf0']:.2f}"),
        ("Max drawdown", lambda m: pct(m["max_drawdown"])),
        ("CVaR 95% (daily)", lambda m: f"{m['cvar95_daily']:.2%}"),
        ("Turnover / year (one-way)", lambda m: f"{m['turnover_per_year']:.2f}x"),
        ("Costs paid (Rs)", lambda m: f"{m['costs_paid_inr']:,.0f}"),
    ]
    out = [
        "# Paper portfolio and crash tests (Phase 7)",
        "",
        "Virtual Rs 1,00,000. Paper money only. Research project. Not investment advice.",
        "",
        f"- Git commit `{rep['git_commit']}`, created {rep['created_utc']} UTC",
        f"- Universe: {rep['universe_label']}; {rep['period']}",
        f"- {rep['first_day']} to {rep['last_day']}; all figures after costs",
        *[f"- {k}: {v}" for k, v in rep["rules"].items()],
        "",
        "| metric | " + " | ".join(names) + " |",
        "|---|" + "---|" * len(names),
    ]
    out += [f"| {label} | " + " | ".join(f(t[n]) for n in names) + " |" for label, f in rows]
    mc = rep["monte_carlo"]
    out += [
        "",
        f"## Monte Carlo ({mc['method']})",
        "",
        "| | " + " | ".join(names) + " |",
        "|---|" + "---|" * len(names),
    ]
    for key, label in [
        ("median_1y_return", "median 1-year return"),
        ("p5_1y_return", "5th percentile 1-year return"),
        ("cvar95_1y_return", "average of worst 5% of years"),
        ("prob_loss_over_20pct", "P(lose > 20% in a year)"),
        ("median_max_drawdown", "median max drawdown"),
        ("p5_max_drawdown", "5th percentile max drawdown"),
    ]:
        out.append(f"| {label} | " + " | ".join(pct(mc[n][key]) for n in names) + " |")
    c = rep["crash_2020"]
    out += [
        "",
        "## Feb-Mar 2020 replay",
        "",
        "| | return | max drawdown | worst day |",
        "|---|---|---|---|",
    ]
    for n, w in c["path_during_crash"].items():
        out.append(
            f"| {n} (actual path) | {pct(w['return'])} | {pct(w['max_drawdown'])} "
            f"| {pct(w['worst_day'])} |"
        )
    for key, label in [
        (
            "latest_min_cvar_weights_replayed",
            f"min_cvar weights of {c['latest_weights_date']}, held",
        ),
        ("equal_weight_replayed", "equal weight over the same stocks, held"),
    ]:
        w = c[key]
        out.append(
            f"| {label} | {pct(w['return'])} | {pct(w['max_drawdown'])} | {pct(w['worst_day'])} |"
        )
    out += ["", f"![portfolio]({rep['chart']})"]
    return "\n".join(out) + "\n"
