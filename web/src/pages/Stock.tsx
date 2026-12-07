import { useState } from "react";
import { BandChart } from "../components/charts";
import { pct, useData, type Stocks } from "../data";

export default function Stock() {
  const { data, error } = useData<Stocks>("stocks");
  const tickers = Object.keys(data ?? {}).sort();
  const [ticker, setTicker] = useState("RELIANCE.NS");
  if (error) return <div className="empty">{error}</div>;
  if (!data) return <div className="empty">Loading…</div>;
  const t = data[ticker] ? ticker : tickers[0];
  const s = data[t];
  const rows = s.rows;
  const misses = rows.filter((r) => r[3] != null && r[1] != null && r[2] != null && (r[3] < r[1] || r[3] > r[2])).length;
  return (
    <>
      <h2>Past ranges vs actual</h2>
      <p className="sub">
        Each day's 80% range for the next day's log return (GJR-GARCH with adaptive conformal
        scaling), against what happened. Last {rows.length} development-period trading days. Ranges, not price targets.
      </p>
      <label>
        <span className="sub" style={{ marginRight: 8 }}>Stock</span>
        <select value={t} onChange={(e) => setTicker(e.target.value)}>
          {tickers.map((k) => <option key={k} value={k}>{k.replace(".NS", "")}</option>)}
        </select>
      </label>
      <div className="tiles" style={{ marginTop: 12 }}>
        <div className="tile"><div className="label">Coverage</div><div className="value">{pct(s.coverage)}</div><div className="note">target 80%</div></div>
        <div className="tile"><div className="label">Outside the range</div><div className="value">{misses}</div><div className="note">of {rows.length} days</div></div>
      </div>
      <div className="card"><BandChart rows={rows} /></div>
      <details>
        <summary>Table view (last 30 days)</summary>
        <div className="card table-wrap">
          <table>
            <thead><tr><th>day</th><th>lower</th><th>upper</th><th>actual</th><th></th></tr></thead>
            <tbody>
              {rows.slice(-30).reverse().map((r) => {
                const inside = r[3] != null && r[1] != null && r[2] != null && r[1] <= r[3] && r[3] <= r[2];
                return (
                  <tr key={r[0]}>
                    <td>{r[0]}</td><td>{pct(r[1], 2)}</td><td>{pct(r[2], 2)}</td><td>{pct(r[3], 2)}</td>
                    <td>{inside ? "✓ inside" : "✕ outside"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
