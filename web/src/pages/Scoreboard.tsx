import { LineChart } from "../components/charts";
import { num, pct, useData, type Live, type Summary } from "../data";

const LIVE_TARGET_DAYS = 60;

export default function Scoreboard() {
  const { data: live, error: liveErr } = useData<Live>("live");
  const { data: sum, error: sumErr } = useData<Summary>("summary");
  if (liveErr || sumErr) {
    return <div className="empty">Failed to load data: {liveErr ?? sumErr}</div>;
  }
  const models = Object.entries(live?.scoreboard.models ?? {});
  const main = live?.scoreboard.models["gjr_garch_t+aci@v1"];
  const ranges = sum?.ranges;
  const aci = ranges ? ranges.results[ranges.base_model].adaptive_conformal.overall : null;
  const vol = sum?.volatility?.stocks.table.find((r: { model: string }) => r.model === sum.volatility.stocks.best_model);
  const ft = sum?.final_test;
  return (
    <>
      <h2>Live record</h2>
      <p className="sub">
        Every evening a hash of tomorrow's forecasts is published before the market opens; the
        forecasts and salt are revealed after scoring. Late forecasts are void. The success
        target is 78–82% coverage over {LIVE_TARGET_DAYS} live trading days.
      </p>
      <div className="tiles">
        <div className="tile">
          <div className="label">Live trading days scored</div>
          <div className="value">{main?.trading_days_scored ?? 0} / {LIVE_TARGET_DAYS}</div>
          <div className="note">GJR-GARCH + adaptive conformal</div>
        </div>
        <div className="tile">
          <div className="label">Live 80% range coverage</div>
          <div className="value">{main?.coverage == null ? "–" : pct(main.coverage)}</div>
          <div className="note">{main ? `${main.forecasts_scored} forecasts, ${main.void} void` : "no scored days yet"}</div>
        </div>
        <div className="tile">
          <div className="label">Published commitments</div>
          <div className="value">{live?.commitments.length ?? 0}</div>
          <div className="note">verify with <span className="mono">uv run nifty verify</span></div>
        </div>
      </div>
      {models.length > 0 ? (
        <div className="card">
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>model version</th><th>days</th><th>coverage</th><th>mean QLIKE</th><th>avg width</th><th>void</th></tr>
              </thead>
              <tbody>
                {models.map(([k, m]) => (
                  <tr key={k}>
                    <td>{k}{/chronos|timesfm/.test(k) ? " ⚠" : ""}</td>
                    <td>{m.trading_days_scored}</td><td>{pct(m.coverage)}</td>
                    <td>{num(m.mean_daily_qlike, 3)}</td><td>{num(m.avg_width_pct)}%</td><td>{m.void}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {main && main.daily.length > 1 && (
            <LineChart title="Live daily coverage" dates={main.daily.map((d) => d.date)} format={(v) => pct(v, 0)}
              series={[{ key: "c", label: "daily coverage", color: "var(--s1)", values: main.daily.map((d) => d.coverage) }]} height={200} />
          )}
        </div>
      ) : live ? (
        <div className="card empty">No live forecasts have been scored yet. The record starts once the daily job runs.</div>
      ) : (
        <div className="card empty">Loading…</div>
      )}
      {live && live.commitments.length > 0 && (
        <details>
          <summary>Commitments ({live.commitments.length})</summary>
          <div className="card table-wrap">
            <table>
              <thead><tr><th>target day</th><th>published (UTC)</th><th>forecasts</th><th>sha256</th><th>status</th></tr></thead>
              <tbody>
                {live.commitments.map((c) => (
                  <tr key={c.target_date}>
                    <td>{c.target_date}</td><td>{c.created_at_utc.replace("T", " ").slice(0, 16)}</td><td>{c.n_forecasts}</td>
                    <td className="mono">{c.sha256.slice(0, 16)}…</td>
                    <td><span className={`badge ${c.status === "ok" ? "ok" : c.status === "pending" ? "" : "bad"}`}>{c.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}

      {ft && (
        <>
          <h2>Final test ({ft.window.start} to {ft.window.end}, run once)</h2>
          <p className="sub">The held-out 12 months before the project started, run a single time after development ended.</p>
          <div className="tiles">
            <div className="tile"><div className="label">80% range coverage</div><div className="value">{pct(ft.ranges.coverage)}</div><div className="note">{ft.ranges.n} forecasts</div></div>
            <div className="tile"><div className="label">{ft.volatility.frozen_choice} vs EWMA (QLIKE)</div><div className="value">p = {num(ft.volatility.best_p_beats_ewma, 3)}</div><div className="note">one-sided Diebold-Mariano</div></div>
          </div>
        </>
      )}

      <h2>Backtest headline (development period)</h2>
      <p className="sub">{ranges?.universe_label}. Numbers come from saved runs in reports/.</p>
      <div className="tiles">
        <div className="tile"><div className="label">80% range coverage (ACI)</div><div className="value">{pct(aci?.coverage)}</div>
          <div className="note">CI {pct(aci?.daily_coverage_ci95[0])}–{pct(aci?.daily_coverage_ci95[1])}</div></div>
        <div className="tile"><div className="label">High-volatility coverage</div>
          <div className="value">{ranges ? pct(ranges.results[ranges.base_model].adaptive_conformal.high_vol.coverage) : "–"}</div>
          <div className="note">VIX top quartile</div></div>
        <div className="tile"><div className="label">Best vol model vs EWMA</div><div className="value">p = {num(vol?.p_better_than_ewma, 4)}</div>
          <div className="note">{sum?.volatility?.stocks.best_model}, QLIKE, Diebold-Mariano</div></div>
      </div>
    </>
  );
}
