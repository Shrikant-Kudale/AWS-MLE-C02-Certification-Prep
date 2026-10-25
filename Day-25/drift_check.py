"""Population Stability Index (PSI) drift check that needs only boto3 and pandas.

Compares a headered baseline CSV with headerless or headered current CSV files under an
S3 prefix, then publishes PSI values as CloudWatch custom metrics. Run it on a schedule
(EventBridge Scheduler with Lambda or a processing job). Only numeric columns are checked.
"""
import argparse
import io
import math

import boto3
import pandas as pd


def split_uri(uri):
    bucket, _, key = uri.replace("s3://", "", 1).partition("/")
    return bucket, key


def read_csv(s3, bucket, key, **kwargs):
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    return pd.read_csv(io.BytesIO(body), **kwargs)


def psi(expected, actual, bins=10):
    """PSI = sum((a - e) * ln(a / e)) over quantile bins of the baseline."""
    cuts = sorted(set(expected.quantile([i / bins for i in range(1, bins)]).tolist()))
    edges = [-math.inf] + cuts + [math.inf]
    e = pd.cut(expected, edges).value_counts(sort=False) / len(expected)
    a = pd.cut(actual, edges).value_counts(sort=False) / len(actual)
    floor = 1e-4
    return float(sum((max(av, floor) - max(ev, floor)) * math.log(max(av, floor) / max(ev, floor))
                     for ev, av in zip(e, a)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="s3://bucket/key.csv with header")
    parser.add_argument("--current-prefix", required=True, help="s3://bucket/prefix/ of CSV files")
    parser.add_argument("--current-has-header", action="store_true")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--namespace", default="Lab/Drift")
    parser.add_argument("--min-rows", type=int, default=200)
    parser.add_argument("--region")
    args = parser.parse_args()

    session = boto3.Session(region_name=args.region)
    s3 = session.client("s3")
    baseline = read_csv(s3, *split_uri(args.baseline))

    bucket, prefix = split_uri(args.current_prefix)
    frames = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            if not obj["Key"].endswith(".csv"):
                continue
            if args.current_has_header:
                frames.append(read_csv(s3, bucket, obj["Key"]))
            else:
                frames.append(read_csv(s3, bucket, obj["Key"], header=None,
                                       names=list(baseline.columns)))
    if not frames:
        raise SystemExit("No current CSV data found.")
    current = pd.concat(frames, ignore_index=True)
    if len(current) < args.min_rows:
        raise SystemExit(f"Only {len(current)} rows; need {args.min_rows} for a stable estimate.")

    scores = {}
    for column in baseline.select_dtypes("number").columns:
        if column in current:
            values = pd.to_numeric(current[column], errors="coerce").dropna()
            if len(values):
                scores[column] = psi(baseline[column].dropna(), values)
    if not scores:
        raise SystemExit("No comparable numeric columns.")

    dimension = {"Name": "EndpointName", "Value": args.endpoint}
    metrics = [{"MetricName": "PSI", "Value": value, "Unit": "None",
                "Dimensions": [dimension, {"Name": "Feature", "Value": name}]}
               for name, value in scores.items()]
    metrics.append({"MetricName": "MaxPSI", "Value": max(scores.values()), "Unit": "None",
                    "Dimensions": [dimension]})
    cloudwatch = session.client("cloudwatch")
    for start in range(0, len(metrics), 500):
        cloudwatch.put_metric_data(Namespace=args.namespace, MetricData=metrics[start:start + 500])

    for name, value in sorted(scores.items(), key=lambda item: -item[1]):
        print(f"{name}\t{value:.4f}")


if __name__ == "__main__":
    main()
