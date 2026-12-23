"""Freeze the dev-stage selection and configuration before any held-out evaluation.

    python -m experiments.freeze [--out experiments/out]

Writes freeze.json with the hashes of the configuration, the selected settings and the dev units,
and a timestamp. tables.py --stage test refuses to run if any of them changed afterwards. Refreezing
is possible but leaves the earlier freeze file in freeze_history/, so a changed decision stays visible.
"""
import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

from experiments.tables import digest

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "experiments/out"))
    args = ap.parse_args(argv)
    out = Path(args.out)
    sel_path = out / "selection.json"
    if not sel_path.exists():
        print("run `python -m experiments.tables --stage dev` first", file=sys.stderr)
        return 2
    sel = json.loads(sel_path.read_text())
    freeze = {"frozen_at": dt.datetime.now(dt.timezone.utc).isoformat(), "config_sha256": sel["config_sha256"],
              "selection_sha256": digest(sel["selection"]), "dev_units_sha256": sel["dev_units_sha256"],
              "selection": sel["selection"]}
    target = out / "freeze.json"
    if target.exists():
        history = out / "freeze_history"
        history.mkdir(exist_ok=True)
        shutil.copy(target, history / f"freeze-{len(list(history.iterdir())) + 1}.json")
    target.write_text(json.dumps(freeze, indent=1))
    print(f"frozen at {freeze['frozen_at']}: {freeze['selection']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
