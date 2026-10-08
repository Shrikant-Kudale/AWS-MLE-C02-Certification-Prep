"""Pre-training class imbalance (CI) and label disparity (DPL), with optional oversampling."""
import argparse
import json

import pandas as pd


def metrics(frame, label, facet, disadvantaged, positive):
    is_d = frame[facet].astype(str) == disadvantaged
    group_d, group_a = frame[is_d], frame[~is_d]
    if group_d.empty or group_a.empty:
        raise SystemExit("Both facet groups need at least one row.")
    q_a = (group_a[label].astype(str) == positive).mean()
    q_d = (group_d[label].astype(str) == positive).mean()
    return {
        "n_a": len(group_a),
        "n_d": len(group_d),
        "CI": (len(group_a) - len(group_d)) / len(frame),
        "DPL": float(q_a - q_d),
    }


def oversample(frame, label, seed):
    """Random oversampling of every label class up to the largest class. Training data only."""
    target = frame[label].value_counts().max()
    parts = []
    for _, group in frame.groupby(label):
        extra = group.sample(target - len(group), replace=True, random_state=seed)
        parts.extend([group, extra])
    return pd.concat(parts).sample(frac=1, random_state=seed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--facet", required=True)
    parser.add_argument("--disadvantaged", required=True)
    parser.add_argument("--positive", default="1")
    parser.add_argument("--oversample-out")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    frame = pd.read_csv(args.csv).dropna(subset=[args.label, args.facet])
    report = metrics(frame, args.label, args.facet, args.disadvantaged, args.positive)
    print(json.dumps(report, indent=2))
    if args.oversample_out:
        oversample(frame, args.label, args.seed).to_csv(args.oversample_out, index=False)


if __name__ == "__main__":
    main()
