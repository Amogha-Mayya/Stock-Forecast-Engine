"""Command-line entry point: ``uv run nifty <command>``.

Commands that belong to later phases exit with code 2 and say which phase builds
them, so nobody mistakes a stub for a working pipeline.
"""

from __future__ import annotations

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


def _not_built(command: str, phase: int, config: Path) -> None:
    load_settings(config)  # still validate config so typos surface early
    typer.echo(f"`nifty {command}` is not built yet (Phase {phase}).", err=True)
    raise typer.Exit(code=2)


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


@app.command()
def backtest(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Run the walk-forward backtests (development data only); write to reports/."""
    from nifty.evaluation.vol_backtest import run_vol_backtest

    s = load_settings(config)
    rep = run_vol_backtest(s)
    typer.echo(
        f"Volatility: best model {rep['stocks']['best_model']} (reports/volatility_backtest.md)"
    )

    from nifty.evaluation.range_backtest import run_range_backtest

    rr = run_range_backtest(s)
    aci = rr["results"][rr["base_model"]]["adaptive_conformal"]["overall"]
    typer.echo(f"Ranges: ACI coverage {aci['coverage']:.1%} (reports/range_backtest.md)")


@app.command()
def forecast(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Record forecasts for the next NSE trading day."""
    _not_built("forecast", 4, config)


@app.command()
def score(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Grade past forecasts against realised returns."""
    _not_built("score", 4, config)


@app.command("show-config")
def show_config(config: ConfigOption = DEFAULT_CONFIG_PATH) -> None:
    """Validate and print the settings."""
    settings = load_settings(config)
    typer.echo(settings.model_dump_json(indent=2))
    typer.echo(f"Development data ends: {settings.development_end}")
