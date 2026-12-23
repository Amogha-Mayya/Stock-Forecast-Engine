import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from nifty.api import app as app_module
from nifty.api.export import portfolio_series, stock_detail
from nifty.config import load_settings
from nifty.evaluation.final_test import FinalTestLockedError, run_final_test


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    (tmp_path / "summary.json").write_text(json.dumps({"disclaimer": "x"}))
    (tmp_path / "stocks.json").write_text(json.dumps({"AAA.NS": {"coverage": 0.8, "rows": []}}))
    monkeypatch.setattr(app_module, "DASHBOARD", tmp_path)
    return TestClient(app_module.app)


def test_api_serves_exported_json(client: TestClient) -> None:
    assert "Not investment advice" in client.get("/api/health").json()["disclaimer"]
    assert client.get("/api/summary").json() == {"disclaimer": "x"}
    assert client.get("/api/stocks").json() == ["AAA.NS"]
    assert client.get("/api/stocks/AAA.NS").json()["coverage"] == 0.8
    assert client.get("/api/stocks/ZZZ.NS").status_code == 404
    assert client.get("/api/live").status_code == 404  # not exported: clear error


def test_api_is_read_only(client: TestClient) -> None:
    assert client.post("/api/summary").status_code == 405
    assert client.delete("/api/stocks/AAA.NS").status_code == 405


def test_final_test_refuses_second_run(tmp_path: Path) -> None:
    base = load_settings()
    s = base.model_copy(update={"data": base.data.model_copy(update={"reports_dir": tmp_path})})
    (tmp_path / "final_test").mkdir()
    (tmp_path / "final_test" / "LOCK.json").write_text('{"completed_utc": "earlier"}')
    with pytest.raises(FinalTestLockedError):
        run_final_test(s)


def test_stock_detail_export_marks_coverage() -> None:
    d = pd.to_datetime(["2024-01-02", "2024-01-03"])
    rng = pd.DataFrame(
        {
            "model": "m",
            "ticker": "A",
            "target_date": d,
            "aci_lower": [-0.01, -0.01],
            "aci_upper": [0.01, 0.01],
            "ret": [0.0, 0.05],
        }
    )
    out = stock_detail(rng, "m")
    assert out["A"]["coverage"] == 0.5
    assert out["A"]["rows"][1] == ["2024-01-03", -0.01, 0.01, 0.05]


def test_portfolio_series_drawdown() -> None:
    nav = pd.DataFrame(
        {"x": [100.0, 120.0, 90.0]},
        index=pd.to_datetime(["2024-01-05", "2024-01-12", "2024-01-19"]),
    )
    out = portfolio_series(nav)
    assert out["drawdown"]["x"] == [0.0, 0.0, -0.25]


def test_mount_static_skips_missing_dashboard_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi import FastAPI

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("ok")
    missing_dash = tmp_path / "no_dashboard"
    monkeypatch.setattr(app_module, "DASHBOARD", missing_dash)
    a = FastAPI()
    app_module._mount_static(a, dist)
    assert TestClient(a).get("/").text == "ok"
