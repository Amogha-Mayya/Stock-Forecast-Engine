"""Commit-reveal for forecast files.

Before the market opens we publish only H = SHA-256(salt + "\\n" + file). The file
and the salt stay private. After the target day is scored we publish both, and
anyone can recompute H. A match proves the file existed, unchanged, when H was
published, without publishing tips in advance.

Why a salt: without it, someone could guess plausible files and hash them until one
matched. A random 256-bit salt makes guessing hopeless.
Timestamp: the commitment file is committed to git by a GitHub Actions run, so
GitHub's commit time and run log act as an independent clock.
"""

from __future__ import annotations

import hashlib
import io
import json
import secrets
import subprocess
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from nifty.forecast import Forecast

IST = ZoneInfo("Asia/Kolkata")
DEADLINE_IST = time(9, 0)
SCHEME = "sha256(salt_hex + '\\n' + file_utf8)"
FIELDS = [
    "model_version",
    "symbol",
    "made_on",
    "target_date",
    "mean",
    "sigma",
    "lower_80",
    "upper_80",
]


def deadline_utc(target: date) -> datetime:
    """09:00 IST on the target day, in UTC."""
    return datetime.combine(target, DEADLINE_IST, tzinfo=IST).astimezone(UTC)


def is_late(recorded_at_utc: datetime, target: date) -> bool:
    if recorded_at_utc.tzinfo is None:
        recorded_at_utc = recorded_at_utc.replace(tzinfo=UTC)
    return recorded_at_utc >= deadline_utc(target)


def canonical_csv(rows: list[tuple[str, Forecast]]) -> str:
    """Deterministic text: sorted rows, fixed float format, '\\n' line endings."""
    buf = io.StringIO()
    buf.write(",".join(FIELDS) + "\n")
    for version, f in sorted(rows, key=lambda x: (x[0], x[1].symbol)):
        vals = [
            version,
            f.symbol,
            f.made_on.isoformat(),
            f.target_date.isoformat(),
            *(f"{v:.8f}" for v in (f.mean, f.sigma, f.lower_80, f.upper_80)),
        ]
        buf.write(",".join(vals) + "\n")
    return buf.getvalue()


def new_salt() -> str:
    return secrets.token_hex(32)


def commitment_hash(salt: str, content: str) -> str:
    return hashlib.sha256((salt + "\n" + content).encode("utf-8")).hexdigest()


def commitment_path(live_dir: Path, target: date) -> Path:
    return live_dir / "commitments" / f"{target.isoformat()}.json"


def reveal_dir(live_dir: Path, target: date) -> Path:
    return live_dir / "reveals" / target.isoformat()


def write_commitment(
    live_dir: Path, target: date, digest: str, created: datetime, n: int, models: list[str]
) -> Path:
    path = commitment_path(live_dir, target)
    if path.exists():
        raise FileExistsError(f"commitment for {target} already published")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "target_date": target.isoformat(),
        "sha256": digest,
        "scheme": SCHEME,
        "created_at_utc": created.astimezone(UTC).isoformat(timespec="seconds"),
        "deadline_utc": deadline_utc(target).isoformat(timespec="seconds"),
        "n_forecasts": n,
        "models": sorted(models),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def write_reveal(live_dir: Path, target: date, content: str, salt: str) -> Path:
    d = reveal_dir(live_dir, target)
    d.mkdir(parents=True, exist_ok=True)
    (d / "forecasts.csv").write_text(content, encoding="utf-8", newline="")
    (d / "salt.txt").write_text(salt + "\n", encoding="utf-8")
    return d


@dataclass(frozen=True)
class Verification:
    target_date: str
    status: str  # ok | mismatch | pending | late
    detail: str


def _git_commit_time(path: Path) -> datetime | None:
    """Time of the first git commit that added ``path`` (the public timestamp)."""
    resolved = path.resolve()
    try:
        out = subprocess.run(
            ["git", "log", "--diff-filter=A", "--format=%cI", "--", resolved.name],
            cwd=resolved.parent,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    lines = out.splitlines()
    return datetime.fromisoformat(lines[-1]) if lines else None


def verify_all(live_dir: Path, use_git: bool = True) -> list[Verification]:
    results: list[Verification] = []
    for cpath in sorted((live_dir / "commitments").glob("*.json")):
        c: dict[str, Any] = json.loads(cpath.read_text())
        target = date.fromisoformat(c["target_date"])
        rdir = reveal_dir(live_dir, target)
        created = datetime.fromisoformat(c["created_at_utc"])
        late = is_late(created, target)
        if use_git:
            git_time = _git_commit_time(cpath)
            if git_time is not None and is_late(git_time.astimezone(UTC), target):
                late = True
        if not (rdir / "forecasts.csv").exists():
            results.append(Verification(c["target_date"], "pending", "not revealed yet"))
            continue
        content = (rdir / "forecasts.csv").read_text(encoding="utf-8")
        salt = (rdir / "salt.txt").read_text(encoding="utf-8").strip()
        ok = commitment_hash(salt, content) == c["sha256"]
        if not ok:
            results.append(Verification(c["target_date"], "mismatch", "hash does not match"))
        elif late:
            results.append(
                Verification(c["target_date"], "late", "hash ok, committed after 09:00 IST")
            )
        else:
            results.append(
                Verification(c["target_date"], "ok", "hash ok, committed before 09:00 IST")
            )
    return results
