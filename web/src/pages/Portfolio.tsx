/* eslint-disable @typescript-eslint/no-explicit-any */
import { LineChart, type Series } from "../components/charts";
import { num, pct, rupees, useData, type PortfolioSeries, type Summary } from "../data";

const NAMES: Record<string, { label: string; color: string }> = {
  min_cvar: { label: "min-CVaR", color: "var(--s1)" },
  equal_weight: { label: "equal weight", color: "var(--s2)" },
  niftybees: { label: "NIFTYBEES", color: "var(--s3)" },
};

export default function Portfolio() {
  const { data: s, error: sumErr } = useData<Summary>("summary");
  const { data: ps, error: psErr } = useData<PortfolioSeries>("portfolio_series");
  if (sumErr || psErr) return <div className="empty">Failed to load data: {sumErr ?? psErr}</div>;
  const p = s?.portfolio;
  if (!p) return <div className="empty">Loading…</div>;
  const keys = Object.keys(p.table);
  const series = (src: Record<string, (number | null)[]>): Series[] =>
    keys.map((k) => ({ key: k, label: NAMES[k]?.label ?? k, color: NAMES[k]?.color ?? "var(--ink-2)", values: src[k] }));
  const rows: [string, (m: any) => string][] = [
    ["Final value", (m) => rupees(m.final_value_inr)],
    ["CAGR", (m) => pct(m.cagr)],
    ["Volatility", (m) => pct(m.volatility)],
    ["Sharpe (rf 0)", (m) => num(m.sharpe_rf0)],
    ["Max drawdown", (m) => pct(m.max_drawdown)],
    ["CVaR 95% (daily)", (m) => pct(m.cvar95_daily, 2)],
    ["Turnover / year", (m) => `${num(m.turnover_per_year)}x`],
    ["Costs paid", (m) => rupees(m.costs_paid_inr)],
  ];
  const crash = p.crash_2020;
  return (
    <>
      <h2>Paper portfolio (virtual Rs 1,00,000)</h2>
      <p className="sub">
        Paper money only. Long-only, max 10% per stock, weekly signal filled at the next session's
        close, 0.20% cost per side. {p.first_day} to {p.last_day}, after costs. {p.universe_label}.
      </p>
      <div className="card table-wrap">
        <table>
          <thead><tr><th>metric</th>{keys.map((k) => <th key={k}>{NAMES[k]?.label ?? k}</th>)}</tr></thead>
          <tbody>{rows.map(([label, f]) => (
            <tr key={label}><td>{label}</td>{keys.map((k) => <td key={k}>{f(p.table[k])}</td>)}</tr>))}
          </tbody>
        </table>
      </div>
      {ps && (
        <>
          <div className="card">
            <LineChart title="Portfolio value, log scale" dates={ps.dates} series={series(ps.nav)} log
              format={(v) => `${(v / 1e5).toFixed(v < 2e5 ? 1 : 0)}L`} />
            <p className="sub">Value in rupee lakh, log scale, weekly.</p>
          </div>
          <div className="card">
            <LineChart title="Drawdown from peak" dates={ps.dates} series={series(ps.drawdown)} zeroLine height={220}
              format={(v) => pct(v, 0)} />
            <p className="sub">Drawdown from the running peak.</p>
          </div>
        </>
      )}
      <h2>Crash test: Feb–Mar 2020</h2>
      <div className="card table-wrap">
        <table>
          <thead><tr><th></th><th>return</th><th>max drawdown</th><th>worst day</th></tr></thead>
          <tbody>
            {Object.entries(crash.path_during_crash).map(([k, w]: [string, any]) => (
              <tr key={k}><td>{NAMES[k]?.label ?? k} (actual path)</td><td>{pct(w.return)}</td><td>{pct(w.max_drawdown)}</td><td>{pct(w.worst_day)}</td></tr>))}
            <tr><td>min-CVaR weights of {crash.latest_weights_date}, held</td><td>{pct(crash.latest_min_cvar_weights_replayed.return)}</td>
              <td>{pct(crash.latest_min_cvar_weights_replayed.max_drawdown)}</td><td>{pct(crash.latest_min_cvar_weights_replayed.worst_day)}</td></tr>
          </tbody>
        </table>
      </div>
      <h2>Monte Carlo (block bootstrap, one-year paths)</h2>
      <div className="card table-wrap">
        <table>
          <thead><tr><th></th>{keys.map((k) => <th key={k}>{NAMES[k]?.label ?? k}</th>)}</tr></thead>
          <tbody>
            {[["median 1-year return", "median_1y_return"], ["5th percentile", "p5_1y_return"], ["P(lose > 20%)", "prob_loss_over_20pct"], ["median max drawdown", "median_max_drawdown"]].map(([label, key]) => (
              <tr key={key}><td>{label}</td>{keys.map((k) => <td key={k}>{pct(p.monte_carlo[k][key])}</td>)}</tr>))}
          </tbody>
        </table>
      </div>
    </>
  );
}
