import { useEffect, useState } from "react";
import Models from "./pages/Models";
import Portfolio from "./pages/Portfolio";
import Scoreboard from "./pages/Scoreboard";
import Stock from "./pages/Stock";

const PAGES = [
  { id: "scoreboard", label: "Scoreboard", el: <Scoreboard /> },
  { id: "stock", label: "Stock detail", el: <Stock /> },
  { id: "models", label: "Model comparison", el: <Models /> },
  { id: "portfolio", label: "Portfolio & crash tests", el: <Portfolio /> },
];

function useHash(): string {
  const [h, setH] = useState(() => window.location.hash.slice(1) || "scoreboard");
  useEffect(() => {
    const on = () => setH(window.location.hash.slice(1) || "scoreboard");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return h;
}

export default function App() {
  const page = useHash();
  const current = PAGES.find((p) => p.id === page) ?? PAGES[0];
  return (
    <div className="shell">
      <header className="top">
        <h1>NIFTY 50 Forecasting Engine</h1>
        <span className="sub" style={{ margin: 0 }}>Next-day return ranges and volatility, graded honestly</span>
      </header>
      <div className="disclaimer" role="note"><strong>Research project. Not investment advice.</strong> Ranges, not price targets. Paper money only.</div>
      <nav className="tabs">
        {PAGES.map((p) => (
          <a key={p.id} href={`#${p.id}`} className={p.id === current.id ? "active" : ""}>{p.label}</a>
        ))}
      </nav>
      <main>{current.el}</main>
    </div>
  );
}
