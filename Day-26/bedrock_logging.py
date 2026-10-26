"""Enable, inspect, query and disable Amazon Bedrock model invocation logging.

The configuration is a single setting per account and Region. 'enable' creates the log
group if needed; the S3 bucket, delivery role and KMS key must already exist.
"""
import argparse
import json
import time

import boto3


def enable(args, session):
    bedrock = session.client("bedrock")
    existing = bedrock.get_model_invocation_logging_configuration().get("loggingConfig")
    if existing and not args.force:
        raise SystemExit("Logging is already configured; rerun with --force to replace it:\n"
                         + json.dumps(existing, indent=2))
    logs = session.client("logs")
    try:
        kwargs = {"logGroupName": args.log_group}
        if args.kms_key_arn:
            # The key policy must allow the CloudWatch Logs service principal.
            kwargs["kmsKeyId"] = args.kms_key_arn
        logs.create_log_group(**kwargs)
    except logs.exceptions.ResourceAlreadyExistsException:
        print("Log group already exists")
    logs.put_retention_policy(logGroupName=args.log_group, retentionInDays=args.retention_days)

    bedrock.put_model_invocation_logging_configuration(loggingConfig={
        "cloudWatchConfig": {
            "logGroupName": args.log_group,
            "roleArn": args.role_arn,
            "largeDataDeliveryS3Config": {"bucketName": args.bucket, "keyPrefix": "large"},
        },
        "s3Config": {"bucketName": args.bucket, "keyPrefix": "invocations"},
        "textDataDeliveryEnabled": True,
        "imageDataDeliveryEnabled": False,
        "embeddingDataDeliveryEnabled": False,
    })
    print("Invocation logging enabled")


def query(args, session):
    logs = session.client("logs")
    end = int(time.time())
    query_id = logs.start_query(
        logGroupName=args.log_group,
        startTime=end - args.hours * 3600,
        endTime=end,
        queryString=(
            "stats count(*) as calls, sum(input.inputTokenCount) as inputTokens, "
            "sum(output.outputTokenCount) as outputTokens by modelId, identity.arn "
            "| sort outputTokens desc"
        ),
    )["queryId"]
    while True:
        result = logs.get_query_results(queryId=query_id)
        if result["status"] not in ("Scheduled", "Running"):
            break
        time.sleep(2)
    if result["status"] != "Complete":
        raise SystemExit(f"Query ended with status {result['status']}")
    for row in result["results"]:
        print({field["field"]: field["value"] for field in row})


def show(args, session):
    config = session.client("bedrock").get_model_invocation_logging_configuration()
    print(json.dumps(config.get("loggingConfig", {}), indent=2))


def disable(args, session):
    session.client("bedrock").delete_model_invocation_logging_configuration()
    print("Invocation logging disabled; existing logs and objects were not deleted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("enable")
    p.add_argument("--bucket", required=True)
    p.add_argument("--log-group", required=True)
    p.add_argument("--role-arn", required=True)
    p.add_argument("--kms-key-arn")
    p.add_argument("--retention-days", type=int, default=30)
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("query")
    p.add_argument("--log-group", required=True)
    p.add_argument("--hours", type=int, default=24)
    sub.add_parser("show")
    sub.add_parser("disable")
    args = parser.parse_args()
    session = boto3.Session(region_name=args.region)
    {"enable": enable, "query": query, "show": show, "disable": disable}[args.command](args, session)


if __name__ == "__main__":
    main()
