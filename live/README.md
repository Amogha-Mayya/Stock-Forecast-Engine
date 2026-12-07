# Live record (public half of commit-reveal)

- `commitments/<target>.json`: published the evening before `<target>`, before 09:00 IST.
  Contains only `sha256(salt + "\n" + forecasts.csv)`.
- `reveals/<target>/`: the forecast file and salt, published after `<target>` is scored.
- `scoreboard.json`: live coverage and QLIKE per model version.

Check every hash yourself: `uv run nifty verify`.

Research project. Not investment advice.
