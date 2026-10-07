"""Contract check, deduplication, imputation and IQR capping for the Day 07 sample schema.

Use --fit on training data to save statistics; omit it to reuse them elsewhere.
"""
import argparse
import json
import sys

import pandas as pd

REQUIRED = ["customer_id", "signup_date", "age", "plan", "monthly_spend"]
NUMERIC = ["age", "monthly_spend"]


def check_contract(frame):
    missing = [c for c in REQUIRED if c not in frame.columns]
    if missing:
        sys.exit(f"Schema contract failed, missing columns: {missing}")


def deduplicate(frame):
    """Keep the latest signup_date per customer_id."""
    ordered = frame.assign(_d=pd.to_datetime(frame["signup_date"], errors="coerce"))
    ordered = ordered.sort_values("_d", na_position="first")
    return ordered.drop_duplicates("customer_id", keep="last").drop(columns="_d")


def fit(frame):
    stats = {"numeric": {}, "plan_mode": str(frame["plan"].mode(dropna=True).iloc[0])}
    for column in NUMERIC:
        values = pd.to_numeric(frame[column], errors="coerce")
        q1, q3 = values.quantile([0.25, 0.75])
        spread = q3 - q1
        stats["numeric"][column] = {
            "median": float(values.median()),
            "low": float(q1 - 1.5 * spread),
            "high": float(q3 + 1.5 * spread),
        }
    return stats


def transform(frame, stats):
    result = frame.copy()
    for column, s in stats["numeric"].items():
        values = pd.to_numeric(result[column], errors="coerce")
        result[f"{column}_was_missing"] = values.isna().astype(int)
        result[column] = values.fillna(s["median"]).clip(s["low"], s["high"])
    result["plan"] = result["plan"].fillna(stats["plan_mode"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--stats", required=True)
    parser.add_argument("--fit", action="store_true")
    args = parser.parse_args()

    frame = pd.read_csv(args.input)
    check_contract(frame)
    frame = frame.dropna(subset=["customer_id"])
    if args.fit:
        frame = deduplicate(frame)
        stats = fit(frame)
        with open(args.stats, "w", encoding="utf-8") as handle:
            json.dump(stats, handle, indent=2)
    else:
        with open(args.stats, encoding="utf-8") as handle:
            stats = json.load(handle)
        frame = deduplicate(frame)
    transform(frame, stats).to_csv(args.output, index=False)
    print(f"Wrote {len(frame)} rows to {args.output}")


if __name__ == "__main__":
    main()
