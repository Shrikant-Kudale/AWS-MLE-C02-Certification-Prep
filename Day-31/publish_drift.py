"""Publish the number of drifted features as the metric used by the capstone alarm."""
import argparse

import boto3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", required=True)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--count", type=int, required=True)
    args = parser.parse_args()
    boto3.client("cloudwatch", region_name=args.region).put_metric_data(
        Namespace=args.namespace,
        MetricData=[{"MetricName": "DriftedFeatures", "Value": args.count, "Unit": "Count"}])
    print("Published")


if __name__ == "__main__":
    main()
