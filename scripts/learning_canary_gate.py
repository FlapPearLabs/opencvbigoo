from __future__ import annotations

import argparse
import json
from pathlib import Path


def _edge_weighted_score(metrics: dict) -> float:
    edge_mastery = metrics.get("edge_mastery", {}) if isinstance(metrics, dict) else {}
    if not isinstance(edge_mastery, dict):
        return 0.0
    vals = []
    for edge in ("blur", "occlusion", "partial", "low_exposure"):
        row = edge_mastery.get(edge, {})
        if not isinstance(row, dict):
            continue
        precision = float(row.get("precision", 0.0))
        confidence = float(row.get("confidence", 0.0))
        vals.append(max(0.0, min(1.0, precision * confidence)))
    if not vals:
        return 0.0
    return float(sum(vals) / len(vals))


def compute_score(payload: dict) -> tuple[float, dict]:
    metrics = payload.get("metrics", {}) if isinstance(payload, dict) else {}
    if not isinstance(metrics, dict):
        metrics = {}

    a = float(metrics.get("override_precision", payload.get("A", 0.0)))
    b = float(payload.get("B", _edge_weighted_score(metrics)))
    c = float(
        payload.get("C", 1.0 if not bool(payload.get("drift_degraded", False)) else 0.0)
    )
    d = float(payload.get("D", payload.get("soak_pass_ratio", 0.0)))
    e = float(payload.get("E", payload.get("compat_score", 1.0)))

    score = 0.25 * a + 0.20 * b + 0.20 * c + 0.20 * d + 0.15 * e
    return score, {"A": a, "B": b, "C": c, "D": d, "E": e}


def main() -> int:
    parser = argparse.ArgumentParser(description="BigO long-run canary release gate")
    parser.add_argument(
        "--input", type=str, required=True, help="input json with metrics"
    )
    parser.add_argument("--output", type=str, required=True, help="output report path")
    parser.add_argument("--threshold", type=float, default=0.90)
    args = parser.parse_args()

    try:
        src = Path(args.input)
        if not src.exists():
            print(
                json.dumps(
                    {"ok": False, "error": f"Input file not found: {args.input}"}
                )
            )
            return 2

        payload = json.loads(src.read_text(encoding="utf-8"))
        score, dims = compute_score(payload)
        threshold = float(args.threshold)
        failed = [k for k, v in dims.items() if float(v) < threshold]

        report = {
            "score": score,
            "threshold": threshold,
            "dimensions": dims,
            "release_blocked": score < threshold,
            "failed_dimensions": failed,
        }

        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            json.dumps(
                {
                    "ok": True,
                    "score": score,
                    "release_blocked": report["release_blocked"],
                }
            )
        )
        return 1 if report["release_blocked"] else 0

    except json.JSONDecodeError as e:
        print(json.dumps({"ok": False, "error": f"Invalid JSON: {e}"}))
        return 3
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
