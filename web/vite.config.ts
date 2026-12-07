import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Relative base: works on GitHub Pages (/<repo>/) and behind FastAPI (/).
export default defineConfig({ plugins: [react()], base: "./" });
