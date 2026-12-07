// Copy the exported dashboard JSON (from saved runs) into public/data.
import { cpSync, existsSync, mkdirSync } from "node:fs";
const src = new URL("../../reports/dashboard/", import.meta.url);
const dst = new URL("../public/data/", import.meta.url);
mkdirSync(dst, { recursive: true });
if (!existsSync(src)) {
  console.error("reports/dashboard missing: run `uv run nifty export-dashboard` first");
  process.exit(1);
}
cpSync(src, dst, { recursive: true });
console.log("copied dashboard data");
