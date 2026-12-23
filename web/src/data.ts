// Loads JSON exported by `uv run nifty export-dashboard` (from saved runs only).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";

export type Summary = {
  disclaimer: string;
  volatility: any | null;
  ranges: any | null;
  ml: any | null;
  comparison: any | null;
  portfolio: any | null;
  final_test: any | null;
  data_quality: any;
};

export type LiveModel = {
  trading_days_scored: number;
  forecasts_scored: number;
  void: number;
  no_data: number;
  coverage: number | null;
  mean_daily_qlike: number | null;
  avg_width_pct: number | null;
  daily: { date: string; coverage: number; qlike: number }[];
};

export type Live = {
  scoreboard: { models: Record<string, LiveModel> };
  commitments: {
    target_date: string;
    sha256: string;
    created_at_utc: string;
    n_forecasts: number;
    status: string;
  }[];
};

export type StockRow = [string, number | null, number | null, number | null];
export type Stocks = Record<string, { coverage: number; rows: StockRow[] }>;
export type PortfolioSeries = {
  dates: string[];
  nav: Record<string, (number | null)[]>;
  drawdown: Record<string, (number | null)[]>;
};

const cache = new Map<string, Promise<unknown>>();

export function load<T>(name: string): Promise<T> {
  if (!cache.has(name)) {
    const p = fetch(`data/${name}.json`).then((r) => {
      if (!r.ok) throw new Error(`${name}: ${r.status}`);
      return r.json();
    });
    p.catch(() => cache.delete(name));
    cache.set(name, p);
  }
  return cache.get(name) as Promise<T>;
}

export function useData<T>(name: string): { data: T | null; error: string | null } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    load<T>(name).then(
      (d) => { if (alive) setData(d); },
      (e: Error) => { if (alive) setError(e.message); },
    );
    return () => { alive = false; };
  }, [name]);
  return { data, error };
}

export const pct = (x: number | null | undefined, d = 1) =>
  x == null || Number.isNaN(x) ? "–" : `${(x * 100).toFixed(d)}%`;
export const num = (x: number | null | undefined, d = 2) =>
  x == null || Number.isNaN(x) ? "–" : x.toFixed(d);
export const rupees = (x: number | null | undefined) =>
  x == null ? "–" : `Rs ${Math.round(x).toLocaleString("en-IN")}`;
