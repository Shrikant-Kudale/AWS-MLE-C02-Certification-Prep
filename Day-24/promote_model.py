"""Gate the newest pending model package on AUC (Day 22 evaluation.json format)."""
import argparse
import json
from urllib.parse import urlparse

import boto3


def read_auc(s3, uri):
    parsed = urlparse(uri)
    body = s3.get_object(Bucket=parsed.netloc, Key=parsed.path.lstrip("/"))["Body"].read()
    return json.loads(body)["binary_classification_metrics"]["auc"]["value"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", required=True)
    parser.add_argument("--group", required=True)
    parser.add_argument("--min-auc", type=float, required=True)
    parser.add_argument("--approve", action="store_true")
    args = parser.parse_args()

    session = boto3.Session(region_name=args.region)
    sm, s3 = session.client("sagemaker"), session.client("s3")
    found = sm.list_model_packages(
        ModelPackageGroupName=args.group, ModelApprovalStatus="PendingManualApproval",
        SortBy="CreationTime", SortOrder="Descending", MaxResults=1,
    )["ModelPackageSummaryList"]
    if not found:
        raise SystemExit("No pending model package.")
    arn = found[0]["ModelPackageArn"]
    package = sm.describe_model_package(ModelPackageName=arn)
    uri = package["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"]
    auc = read_auc(s3, uri)
    print(json.dumps({"modelPackageArn": arn, "auc": auc, "passed": auc >= args.min_auc}))
    if auc < args.min_auc:
        raise SystemExit(1)
    if args.approve:
        sm.update_model_package(
            ModelPackageArn=arn, ModelApprovalStatus="Approved",
            ApprovalDescription=f"AUC {auc:.4f} met threshold {args.min_auc}")
        print("Approved")


if __name__ == "__main__":
    main()
