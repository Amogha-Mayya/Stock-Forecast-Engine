"""Past-only feature panel for the cross-sectional ML model.

Every feature on row (t, stock) uses data up to and including the close of day t.
The target is r[t+1]. Rolling windows require a full window (no partial windows),
and missing returns are never filled.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURE_GROUPS: dict[str, list[str]] = {
    "momentum": ["ret_1", "ret_5", "ret_20"],
    "volatility": ["vol_20"],
    "volume": ["volume_chg"],
    "vix": ["log_vix", "vix_chg_5"],
    "relative": ["rel_1", "rel_5"],
    "hmm": [],  # filled with p0..pK by build_panel
}


def build_panel(
    rets: pd.DataFrame,
    volume: pd.DataFrame,
    index_ret: pd.Series,
    vix: pd.Series,
    hmm_probs: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Long frame indexed by (date, ticker) with features and ``target`` = r[t+1].

    ``rets``/``volume``: sessions x tickers. ``index_ret``/``vix``: on the same grid.
    """
    feats: dict[str, pd.DataFrame] = {
        "ret_1": rets,
        "ret_5": rets.rolling(5, min_periods=5).sum(),
        "ret_20": rets.rolling(20, min_periods=20).sum(),
        "vol_20": rets.rolling(20, min_periods=20).std(),
    }
    vol = volume.where(volume > 0)
    feats["volume_chg"] = pd.DataFrame(np.log(vol / vol.rolling(20, min_periods=20).mean()))
    idx5 = index_ret.rolling(5, min_periods=5).sum()
    feats["rel_1"] = rets.sub(index_ret, axis=0)
    feats["rel_5"] = feats["ret_5"].sub(idx5, axis=0)
    log_vix = np.log(vix)
    feats["log_vix"] = pd.DataFrame({t: log_vix for t in rets.columns}, index=rets.index)
    feats["vix_chg_5"] = pd.DataFrame(
        {t: log_vix - log_vix.shift(5) for t in rets.columns}, index=rets.index
    )
    if hmm_probs is not None:
        hp = hmm_probs.reindex(rets.index)
        for c in hp.columns:
            feats[c] = pd.DataFrame({t: hp[c] for t in rets.columns}, index=rets.index)
    feats["target"] = rets.shift(-1)  # r[t+1]: the only forward-looking column
    long = pd.concat({k: v.stack(future_stack=True) for k, v in feats.items()}, axis=1)
    long.index.names = ["date", "ticker"]
    return long


def feature_columns(groups: list[str], panel: pd.DataFrame) -> list[str]:
    cols: list[str] = []
    for g in groups:
        if g == "hmm":
            cols += sorted(c for c in panel.columns if c.startswith("p") and c[1:].isdigit())
        else:
            cols += FEATURE_GROUPS[g]
    return cols
