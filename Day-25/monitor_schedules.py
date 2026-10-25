"""Data quality and model quality monitoring with SageMaker Model Monitor (SDK v2).

Model Monitor is closed to new customers (effective 2026-07-30). Existing customers only;
other accounts should use drift_check.py. Requires 'sagemaker>=2,<3'.

Subcommands: baseline, schedule, cleanup.
"""
import argparse

from sagemaker import Session
from sagemaker.model_monitor import (
    CronExpressionGenerator,
    DefaultModelMonitor,
    EndpointInput,
    ModelQualityMonitor,
)
from sagemaker.model_monitor.dataset_format import DatasetFormat


def data_schedule_name(endpoint):
    return f"{endpoint}-data-quality"


def model_schedule_name(endpoint):
    return f"{endpoint}-model-quality"


def monitor_kwargs(args, session):
    return dict(
        role=args.role_arn,
        instance_count=1,
        instance_type=args.instance_type,
        volume_size_in_gb=20,
        max_runtime_in_seconds=1800,
        sagemaker_session=session,
    )


def baseline(args, session):
    """Create statistics.json and constraints.json for data quality and, optionally, model quality."""
    data_monitor = DefaultModelMonitor(**monitor_kwargs(args, session))
    data_monitor.suggest_baseline(
        baseline_dataset=args.train_csv_s3,
        dataset_format=DatasetFormat.csv(header=True),
        output_s3_uri=f"{args.output_s3.rstrip('/')}/baseline/data",
        wait=True,
    )
    if args.labeled_csv_s3:
        # CSV with a header and columns "probability" and "label".
        quality_monitor = ModelQualityMonitor(**monitor_kwargs(args, session))
        quality_monitor.suggest_baseline(
            baseline_dataset=args.labeled_csv_s3,
            dataset_format=DatasetFormat.csv(header=True),
            output_s3_uri=f"{args.output_s3.rstrip('/')}/baseline/model",
            problem_type="BinaryClassification",
            probability_attribute="probability",
            probability_threshold_attribute=args.threshold,
            ground_truth_attribute="label",
            wait=True,
        )
    print("Baseline written under", args.output_s3)


def schedule(args, session):
    root = args.output_s3.rstrip("/")
    data_monitor = DefaultModelMonitor(**monitor_kwargs(args, session))
    data_monitor.create_monitoring_schedule(
        monitor_schedule_name=data_schedule_name(args.endpoint),
        endpoint_input=args.endpoint,
        output_s3_uri=f"{root}/reports/data",
        statistics=f"{root}/baseline/data/statistics.json",
        constraints=f"{root}/baseline/data/constraints.json",
        schedule_cron_expression=CronExpressionGenerator.hourly(),
        enable_cloudwatch_metrics=True,
    )
    print("Created", data_schedule_name(args.endpoint))

    if args.ground_truth_s3:
        quality_monitor = ModelQualityMonitor(**monitor_kwargs(args, session))
        quality_monitor.create_monitoring_schedule(
            monitor_schedule_name=model_schedule_name(args.endpoint),
            endpoint_input=EndpointInput(
                endpoint_name=args.endpoint,
                destination="/opt/ml/processing/input",
                # Index of the probability column in a headerless CSV response.
                probability_attribute="0",
                probability_threshold_attribute=args.threshold,
                start_time_offset="-P2D",
                end_time_offset="-P1D",
            ),
            ground_truth_input=args.ground_truth_s3,
            problem_type="BinaryClassification",
            output_s3_uri=f"{root}/reports/model",
            constraints=f"{root}/baseline/model/constraints.json",
            schedule_cron_expression=CronExpressionGenerator.daily(),
            enable_cloudwatch_metrics=True,
        )
        print("Created", model_schedule_name(args.endpoint))


def cleanup(args, session):
    client = session.sagemaker_client
    for name in (data_schedule_name(args.endpoint), model_schedule_name(args.endpoint)):
        try:
            client.delete_monitoring_schedule(MonitoringScheduleName=name)
            print("Deletion requested for", name)
        except client.exceptions.ResourceNotFound:
            print("Not found:", name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("baseline", "schedule", "cleanup"):
        p = sub.add_parser(name)
        p.add_argument("--region")
        if name != "cleanup":
            p.add_argument("--role-arn", required=True)
            p.add_argument("--output-s3", required=True)
            p.add_argument("--instance-type", default="ml.m5.xlarge")
            p.add_argument("--threshold", type=float, default=0.5)
        if name == "baseline":
            p.add_argument("--train-csv-s3", required=True)
            p.add_argument("--labeled-csv-s3")
        else:
            p.add_argument("--endpoint", required=True)
        if name == "schedule":
            p.add_argument("--ground-truth-s3")
    args = parser.parse_args()

    import boto3

    session = Session(boto_session=boto3.Session(region_name=args.region))
    {"baseline": baseline, "schedule": schedule, "cleanup": cleanup}[args.command](args, session)


if __name__ == "__main__":
    main()
