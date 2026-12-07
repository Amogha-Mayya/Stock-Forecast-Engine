"""Command-line entry point: ``uv run nifty <command>``.

Commands that belong to later phases exit with code 2 and say which phase builds
them, so nobody mistakes a stub for a working pipeline.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from nifty.config import DEFAULT_CONFIG_PATH, load_settings

DISCLAIMER = "Research project. Not investment advice."

app = typer.Typer(
    help=f"NIFTY 50 next-day range and volatility forecasts. {DISCLAIMER}",
    no_args_is_help=True,
    add_completion=False,
)

ConfigOption = Annotated[
    Path, typer.Option("--config", help="Path to settings.yaml", exists=True, dir_okay=False)
]


@app.command()
def ingest(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Download and validate daily prices (safe to rerun)."""
    from nifty.data.ingest import run_ingest
    from nifty.data.provider import YFinanceProvider

    report = run_ingest(load_settings(config), YFinanceProvider())
    typer.echo(
        f"Stored {report['stored']}/{report['requested']} tickers through {report['data_end']}."
    )
    typer.echo(f"Missing symbols: {', '.join(report['missing_symbols']) or 'none'}")
    typer.echo(f"Issues: {report['issue_counts'] or 'none'}")
    typer.echo("Report: reports/data_quality.md")


PARTS = ["vol", "ranges", "ml", "portfolio", "foundation"]


@app.command()
def backtest(
    config: ConfigOption = DEFAULT_CONFIG_PATH,
    part: Annotated[
        list[str] | None,
        typer.Option(
            help=f"Run only these parts: {', '.join(PARTS)}. Default: all but foundation."
        ),
    ] = None,
) -> None:
    """Walk-forward backtests on development data only; results go to reports/."""
    s = load_settings(config)
    parts = part or ["vol", "ranges", "ml", "portfolio"]
    unknown = set(parts) - set(PARTS)
    if unknown:
        raise typer.BadParameter(f"unknown parts {sorted(unknown)}")
    if "vol" in parts:
        from nifty.evaluation.vol_backtest import run_vol_backtest

        rep = run_vol_backtest(s)
        typer.echo(
            f"Volatility: best {rep['stocks']['best_model']} -> reports/volatility_backtest.md"
        )
    if "ranges" in parts:
        from nifty.evaluation.range_backtest import run_range_backtest

        rr = run_range_backtest(s)
        aci = rr["results"][rr["base_model"]]["adaptive_conformal"]["overall"]
        typer.echo(f"Ranges: ACI coverage {aci['coverage']:.1%} -> reports/range_backtest.md")
    if "ml" in parts:
        from nifty.evaluation.ml_backtest import run_ml_backtest

        ml = run_ml_backtest(s)
        best = max(ml["table"][1:], key=lambda r: r["oos_r2_vs_zero"])
        typer.echo(
            f"ML: best OOS R² vs zero {best['oos_r2_vs_zero']:+.3%} ({best['model']}) "
            "-> reports/ml_backtest.md"
        )
    if "portfolio" in parts:
        from nifty.portfolio.run import run_portfolio_backtest

        pf = run_portfolio_backtest(s)
        typer.echo(
            f"Portfolio: min-CVaR CAGR {pf['table']['min_cvar']['cagr']:.1%} "
            "-> reports/portfolio.md"
        )
    if "foundation" in parts:
        from nifty.evaluation.foundation_backtest import run_foundation_backtest

        run_foundation_backtest(s)
        typer.echo("Foundation models -> reports/model_comparison.md (possibly contaminated)")


@app.command()
def forecast(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Record forecasts for the next NSE trading day and publish their hash."""
    from datetime import UTC, datetime

    from nifty.live.db import get_engine
    from nifty.live.jobs import forecast_job

    typer.echo(json.dumps(forecast_job(load_settings(config), get_engine(), datetime.now(UTC))))


@app.command()
def score(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Grade past forecasts, void late ones, reveal scored files."""
    from datetime import UTC, datetime

    from nifty.live.db import get_engine
    from nifty.live.jobs import score_job

    typer.echo(json.dumps(score_job(load_settings(config), get_engine(), datetime.now(UTC))))


@app.command()
def live(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Daily job (19:30 IST): skip holidays, ingest, score, then forecast."""
    from nifty.data.provider import YFinanceProvider
    from nifty.live.db import get_engine
    from nifty.live.jobs import run_daily

    out = run_daily(load_settings(config), get_engine(), YFinanceProvider())
    typer.echo(json.dumps(out, default=str))


@app.command()
def verify() -> None:
    """Recompute every revealed hash; fail if any mismatch or late commitment."""
    from nifty.live.commit import verify_all
    from nifty.live.jobs import LIVE_DIR

    results = verify_all(LIVE_DIR)
    for r in results:
        typer.echo(f"{r.target_date}  {r.status:8s} {r.detail}")
    bad = [r for r in results if r.status in ("mismatch", "late")]
    typer.echo(f"{len(results)} commitments, {len(bad)} problems")
    if bad:
        raise typer.Exit(code=1)


@app.command("show-config")
def show_config(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Validate and print the settings."""
    settings = load_settings(config)
    typer.echo(settings.model_dump_json(indent=2))
    typer.echo(f"Development data ends: {settings.development_end}")
