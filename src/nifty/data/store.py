"""Parquet storage for prices: one file per ticker under ``data/raw/``."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd


def ticker_to_filename(ticker: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in ticker)
    return f"{safe}.parquet"


def write_prices(directory: Path, ticker: str, df: pd.DataFrame) -> Path:
    """Write atomically (temp file + rename) so a crash never leaves a half file."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ticker_to_filename(ticker)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp)
    os.replace(tmp, path)
    return path


def read_prices(directory: Path, ticker: str) -> pd.DataFrame:
    path = directory / ticker_to_filename(ticker)
    if not path.exists():
        raise FileNotFoundError(f"no stored prices for {ticker}: run `nifty ingest`")
    return pd.read_parquet(path)


def has_prices(directory: Path, ticker: str) -> bool:
    return (directory / ticker_to_filename(ticker)).exists()
