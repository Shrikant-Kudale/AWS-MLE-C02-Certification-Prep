"""Copy the results of a SageMaker tuning job into managed MLflow.

Requires the mlflow and sagemaker-mlflow packages. Match the mlflow version to the
version of your managed MLflow resource.
"""
import argparse

import boto3
import mlflow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", required=True)
    parser.add_argument("--tuning-job-name", required=True)
    parser.add_argument("--tracking-arn", required=True,
                        help="ARN of the SageMaker managed MLflow tracking server or app")
    parser.add_argument("--experiment", required=True)
    args = parser.parse_args()

    client = boto3.client("sagemaker", region_name=args.region)
    mlflow.set_tracking_uri(args.tracking_arn)
    mlflow.set_experiment(args.experiment)

    paginator = client.get_paginator("list_training_jobs_for_hyper_parameter_tuning_job")
    summaries = [
        item
        for page in paginator.paginate(HyperParameterTuningJobName=args.tuning_job_name)
        for item in page["TrainingJobSummaries"]
    ]

    with mlflow.start_run(run_name=args.tuning_job_name):
        mlflow.set_tag("sagemaker.tuning_job", args.tuning_job_name)
        for summary in summaries:
            name = summary["TrainingJobName"]
            job = client.describe_training_job(TrainingJobName=name)
            with mlflow.start_run(run_name=name, nested=True):
                mlflow.log_params(job.get("HyperParameters", {}))
                mlflow.set_tags({
                    "status": job["TrainingJobStatus"],
                    "image": job["AlgorithmSpecification"].get("TrainingImage", ""),
                    "model_artifacts": job.get("ModelArtifacts", {}).get("S3ModelArtifacts", ""),
                })
                for channel in job.get("InputDataConfig", []):
                    uri = channel.get("DataSource", {}).get("S3DataSource", {}).get("S3Uri", "")
                    mlflow.set_tag(f"data.{channel['ChannelName']}", uri)
                for metric in job.get("FinalMetricDataList", []):
                    # MLflow metric names allow a limited character set, so replace colons.
                    mlflow.log_metric(metric["MetricName"].replace(":", "_"), metric["Value"])
    print(f"Logged {len(summaries)} training jobs")


if __name__ == "__main__":
    main()
