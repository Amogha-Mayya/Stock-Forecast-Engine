/* eslint-disable @typescript-eslint/no-explicit-any */
import { RankedBars } from "../components/charts";
import { num, pct, useData, type Summary } from "../data";

export default function Models() {
  const { data: s, error } = useData<Summary>("summary");
  if (error) return <div className="empty">Failed to load data: {error}</div>;
  if (!s) return <div className="empty">Loading…</div>;
  const v = s.volatility?.stocks;
  const r = s.ranges;
  const c = s.comparison;
  const ml = s.ml;
  return (
    <>
      <p className="sub">All numbers: development period only, {r?.universe_label}.</p>
      {v && (
        <>
          <h2>Volatility forecasts (QLIKE, lower is better)</h2>
          <p className="sub">{v.n_stocks} stocks, {v.n_days} days ({v.first_target} to {v.last_target}). Diebold-Mariano test against EWMA on the daily cross-stock average loss.</p>
          <div className="card table-wrap">
            <table>
              <thead><tr><th>model</th><th>mean QLIKE</th><th>vs EWMA</th><th>p (beats EWMA)</th><th>stocks beating EWMA</th></tr></thead>
              <tbody>{v.table.map((m: any) => (
                <tr key={m.model} className={m.model === v.best_model ? "highlight" : ""}>
                  <td>{m.model}</td><td>{num(m.mean_qlike, 4)}</td><td>{num(m.diff_vs_ewma, 4)}</td>
                  <td>{m.p_better_than_ewma == null ? "–" : num(m.p_better_than_ewma, 4)}</td><td>{pct(m.share_stocks_beating_ewma, 0)}</td>
                </tr>))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {r && (
        <>
          <h2>80% ranges ({r.base_model})</h2>
          <div className="card table-wrap">
            <table>
              <thead><tr><th>method</th><th>coverage</th><th>high-vol coverage</th><th>avg width</th><th>interval score</th><th>stocks failing Kupiec</th></tr></thead>
              <tbody>{Object.entries(r.results[r.base_model]).map(([k, m]: [string, any]) => (
                <tr key={k}><td>{k.replace("_", " ")}</td><td>{pct(m.overall.coverage)}</td><td>{pct(m.high_vol.coverage)}</td>
                  <td>{num(m.overall.avg_width_pct)}%</td><td>{num(m.overall.interval_score_pct)}</td><td>{pct(m.overall.share_stocks_kupiec_reject_5pct, 0)}</td></tr>))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {c && (
        <>
          <h2>All models on identical dates</h2>
          <p className="sub">{c.sampling}; {c.n_dates} dates, {c.n_rows_per_model} forecasts per model. ⚠ Chronos and TimesFM are possibly contaminated: their pretraining may include these prices.</p>
          <div className="card">
            <RankedBars title="Interval score by model" format={(x) => x.toFixed(2)}
              items={c.table.map((m: any) => ({ label: m.model, value: m.interval_score_pct, flag: !!m.label }))} />
            <p className="sub">Interval score of the 80% range (lower is better).</p>
          </div>
          <div className="card table-wrap">
            <table>
              <thead><tr><th>model</th><th>mean QLIKE</th><th>p (beats EWMA)</th><th>coverage</th><th>width</th><th>interval score</th><th>ms / forecast</th></tr></thead>
              <tbody>{c.table.map((m: any) => (
                <tr key={m.model}><td>{m.model}{m.label ? " ⚠" : ""}</td><td>{num(m.mean_qlike, 4)}</td>
                  <td>{m.dm_p_beats_ewma == null ? "–" : num(m.dm_p_beats_ewma, 3)}</td><td>{pct(m.coverage_80)}</td>
                  <td>{num(m.avg_width_pct)}%</td><td>{num(m.interval_score_pct)}</td><td>{num(m.ms_per_forecast)}</td></tr>))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {ml && (
        <>
          <h2>Predicting direction (LightGBM ablation)</h2>
          <p className="sub">Out-of-sample R² against predicting a zero return. Negative means worse than zero. Direction accuracy near 50% is expected; above 55% would be treated as a leak.</p>
          <div className="card table-wrap">
            <table>
              <thead><tr><th>model</th><th>OOS R²</th><th>p (beats zero)</th><th>rank IC</th><th>direction</th></tr></thead>
              <tbody>{ml.table.filter((m: any) => m.direction_acc != null).map((m: any) => (
                <tr key={m.model}><td>{m.model}</td><td>{pct(m.oos_r2_vs_zero, 2)}</td><td>{num(m.dm_p_better_than_zero, 3)}</td>
                  <td>{num(m.rank_ic_mean, 4)}</td><td>{pct(m.direction_acc)} [{pct(m.direction_ci95[0])}, {pct(m.direction_ci95[1])}]</td></tr>))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
