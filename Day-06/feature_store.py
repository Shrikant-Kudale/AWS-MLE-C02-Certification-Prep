"""SageMaker Feature Store lifecycle with boto3, plus an Athena point-in-time join."""
import argparse
import csv
import re
import time

import boto3

ID_FEATURE = "customer_id"
TIME_FEATURE = "event_time"
FEATURES = [
    {"FeatureName": ID_FEATURE, "FeatureType": "String"},
    {"FeatureName": TIME_FEATURE, "FeatureType": "Fractional"},
    {"FeatureName": "txn_count_30d", "FeatureType": "Integral"},
    {"FeatureName": "avg_amount_30d", "FeatureType": "Fractional"},
]


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", value):
        raise argparse.ArgumentTypeError(f"unsafe SQL identifier: {value}")
    return value


def create(session, args):
    sm = session.client("sagemaker")
    offline = {"S3StorageConfig": {"S3Uri": args.offline_s3}, "TableFormat": args.table_format}
    online = {"EnableOnlineStore": True}
    if args.kms_key_id:
        offline["S3StorageConfig"]["KmsKeyId"] = args.kms_key_id
        online["SecurityConfig"] = {"KmsKeyId": args.kms_key_id}
    sm.create_feature_group(
        FeatureGroupName=args.name,
        RecordIdentifierFeatureName=ID_FEATURE,
        EventTimeFeatureName=TIME_FEATURE,
        FeatureDefinitions=FEATURES,
        OnlineStoreConfig=online,
        OfflineStoreConfig=offline,
        RoleArn=args.role_arn,
    )
    deadline = time.time() + 900
    while time.time() < deadline:
        info = sm.describe_feature_group(FeatureGroupName=args.name)
        status = info["FeatureGroupStatus"]
        if status == "Created":
            print("Feature group created")
            return
        if status == "CreateFailed":
            raise SystemExit(info.get("FailureReason", "creation failed"))
        time.sleep(15)
    raise SystemExit("timed out waiting for feature group")


def ingest(session, args):
    runtime = session.client("sagemaker-featurestore-runtime")
    names = [feature["FeatureName"] for feature in FEATURES]
    count = 0
    with open(args.csv, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if not row.get(ID_FEATURE) or not row.get(TIME_FEATURE):
                raise SystemExit(f"row {count + 1}: identifier and event time are required")
            # Missing feature values are omitted rather than sent as empty strings.
            record = [{"FeatureName": n, "ValueAsString": row[n]} for n in names if row.get(n)]
            runtime.put_record(FeatureGroupName=args.name, Record=record)
            count += 1
    print(f"Ingested {count} records")


def get(session, args):
    runtime = session.client("sagemaker-featurestore-runtime")
    response = runtime.get_record(FeatureGroupName=args.name, RecordIdentifierValueAsString=args.id)
    if "Record" not in response:
        print("No online record")
        return
    print({item["FeatureName"]: item["ValueAsString"] for item in response["Record"]})


def pit_query(session, args):
    info = session.client("sagemaker").describe_feature_group(FeatureGroupName=args.name)
    catalog = info["OfflineStoreConfig"]["DataCatalogConfig"]
    database = identifier(catalog["Database"])
    table = identifier(catalog["TableName"])
    # api_invocation_time filter: only values that had actually arrived by label time.
    arrival = "AND to_unixtime(f.api_invocation_time) <= l.label_time" if args.require_arrival else ""
    query = f"""
WITH candidates AS (
    SELECT l.{ID_FEATURE}, l.label_time, l.label,
           f.{TIME_FEATURE} AS feature_event_time,
           f.txn_count_30d, f.avg_amount_30d, f.is_deleted,
           row_number() OVER (
               PARTITION BY l.{ID_FEATURE}, l.label_time
               ORDER BY f.{TIME_FEATURE} DESC, f.api_invocation_time DESC, f.write_time DESC
           ) AS position
    FROM "{args.labels_database}"."{args.labels_table}" l
    JOIN "{database}"."{table}" f
      ON f.{ID_FEATURE} = l.{ID_FEATURE}
     AND f.{TIME_FEATURE} <= l.label_time
     AND f.{TIME_FEATURE} >= l.label_time - {args.max_age_seconds}
     {arrival}
)
SELECT {ID_FEATURE}, label_time, label, feature_event_time, txn_count_30d, avg_amount_30d
FROM candidates
WHERE position = 1 AND NOT is_deleted
"""
    athena = session.client("athena")
    execution_id = athena.start_query_execution(
        QueryString=query,
        ResultConfiguration={"OutputLocation": args.output_s3},
        WorkGroup=args.workgroup,
    )["QueryExecutionId"]
    while True:
        execution = athena.get_query_execution(QueryExecutionId=execution_id)["QueryExecution"]
        state = execution["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(3)
    if state != "SUCCEEDED":
        raise SystemExit(execution["Status"].get("StateChangeReason", state))
    print(f"Training data: {execution['ResultConfiguration']['OutputLocation']}")


def delete(session, args):
    sm = session.client("sagemaker")
    info = sm.describe_feature_group(FeatureGroupName=args.name)
    sm.delete_feature_group(FeatureGroupName=args.name)
    offline = info.get("OfflineStoreConfig", {})
    print("Deletion started. Remove these separately:")
    print("  S3:", offline.get("S3StorageConfig", {}).get("ResolvedOutputS3Uri"))
    print("  Glue table:", offline.get("DataCatalogConfig", {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, handler):
        sub = commands.add_parser(name)
        sub.add_argument("--name", required=True)
        sub.add_argument("--region", required=True)
        sub.set_defaults(handler=handler)
        return sub

    make = command("create", create)
    make.add_argument("--role-arn", required=True)
    make.add_argument("--offline-s3", required=True)
    make.add_argument("--table-format", choices=["Glue", "Iceberg"], default="Glue")
    make.add_argument("--kms-key-id")
    command("ingest", ingest).add_argument("--csv", required=True)
    command("get", get).add_argument("--id", required=True)
    query = command("pit-query", pit_query)
    query.add_argument("--labels-database", required=True, type=identifier)
    query.add_argument("--labels-table", required=True, type=identifier)
    query.add_argument("--output-s3", required=True)
    query.add_argument("--workgroup", default="primary")
    query.add_argument("--max-age-seconds", type=int, default=90 * 86400)
    query.add_argument("--require-arrival", action="store_true",
                       help="exclude values ingested after the label time (not for backfills)")
    command("delete", delete)

    args = parser.parse_args()
    args.handler(boto3.Session(region_name=args.region), args)


if __name__ == "__main__":
    main()
