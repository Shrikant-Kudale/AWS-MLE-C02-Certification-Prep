"""Point-in-time join with pandas merge_asof, next to a leaking latest-value join."""
import argparse

import pandas as pd


def point_in_time_join(labels, features, max_age_seconds):
    # merge_asof requires both sides sorted by the time key.
    labels = labels.sort_values("label_time")
    features = (
        features.sort_values("event_time", kind="stable")
        # For repeated (id, event_time), the last row in file order wins.
        .drop_duplicates(["customer_id", "event_time"], keep="last")
    )
    return pd.merge_asof(
        labels,
        features,
        left_on="label_time",
        right_on="event_time",
        by="customer_id",
        direction="backward",  # only values at or before the label time
        tolerance=float(max_age_seconds),
    )


def leaking_join(labels, features):
    latest = features.sort_values("event_time", kind="stable").groupby("customer_id").tail(1)
    return labels.merge(latest, on="customer_id", how="left")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", required=True, help="CSV with customer_id,event_time,...")
    parser.add_argument("--labels", required=True, help="CSV with customer_id,label_time,label")
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-age-seconds", type=int, default=90 * 86400)
    args = parser.parse_args()

    features = pd.read_csv(args.features, dtype={"customer_id": str})
    labels = pd.read_csv(args.labels, dtype={"customer_id": str})
    features["event_time"] = features["event_time"].astype(float)
    labels["label_time"] = labels["label_time"].astype(float)

    correct = point_in_time_join(labels, features, args.max_age_seconds)
    leaked = leaking_join(labels, features)
    future_rows = int((leaked["event_time"] > leaked["label_time"]).sum())

    correct.to_csv(args.output, index=False)
    print(f"Point-in-time rows: {len(correct)}, without a feature match: "
          f"{int(correct['event_time'].isna().sum())}")
    print(f"A latest-value join would have used future data in {future_rows} of {len(leaked)} rows")


if __name__ == "__main__":
    main()
