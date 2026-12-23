"""FastAPI app: JSON API over the saved reports and the public live record, plus the
built React dashboard. Read-only. Research project. Not investment advice."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from nifty.config import PROJECT_ROOT

DASHBOARD = PROJECT_ROOT / "reports" / "dashboard"
WEB_DIST = PROJECT_ROOT / "web" / "dist"

app = FastAPI(
    title="NIFTY 50 Forecasting Engine",
    description="Research project. Not investment advice.",
    version="0.1.0",
)


def _load(name: str) -> Any:
    path = DASHBOARD / f"{name}.json"
    if not path.exists():
        raise HTTPException(404, f"{name} not exported yet: run `nifty export-dashboard`")
    return json.loads(path.read_text())


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "disclaimer": "Research project. Not investment advice."}


@app.get("/api/summary")
def summary() -> Any:
    return _load("summary")


@app.get("/api/live")
def live() -> Any:
    return _load("live")


@app.get("/api/stocks")
def stocks() -> list[str]:
    return sorted(_load("stocks"))


@app.get("/api/stocks/{ticker}")
def stock(ticker: str) -> Any:
    data = _load("stocks")
    if ticker not in data:
        raise HTTPException(404, f"unknown ticker {ticker}")
    return data[ticker]


@app.get("/api/portfolio")
def portfolio() -> Any:
    return _load("portfolio_series")


def _mount_static(app: FastAPI, dist: Path) -> None:
    if dist.exists():
        if DASHBOARD.exists():
            app.mount("/data", StaticFiles(directory=DASHBOARD), name="data")
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")


_mount_static(app, WEB_DIST)
