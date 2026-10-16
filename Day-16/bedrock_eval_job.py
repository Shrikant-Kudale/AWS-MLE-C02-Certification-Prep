"""Create and manage Amazon Bedrock evaluation jobs (LLM-as-a-judge). Jobs bill tokens."""
import argparse
import json

import boto3

MODEL_METRICS = ["Builtin.Correctness", "Builtin.Completeness", "Builtin.Helpfulness"]


def create_judge_job(client, args):
    response = client.create_evaluation_job(
        jobName=args.job_name,
        roleArn=args.role_arn,
        applicationType="ModelEvaluation",
        evaluationConfig={"automated": {
            "datasetMetricConfigs": [{
                "taskType": "General",
                "dataset": {"name": "custom", "datasetLocation": {"s3Uri": args.dataset_s3}},
                "metricNames": MODEL_METRICS,
            }],
            "evaluatorModelConfig": {"bedrockEvaluatorModels": [
                {"modelIdentifier": args.judge_model_id}]},
        }},
        inferenceConfig={"models": [{"bedrockModel": {
            "modelIdentifier": args.model_id,
            "inferenceParams": json.dumps(
                {"inferenceConfig": {"maxTokens": 512, "temperature": 0.0}}),
        }}]},
        outputDataConfig={"s3Uri": args.output_s3},
    )
    return {"jobArn": response["jobArn"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["judge", "status", "stop", "delete"])
    parser.add_argument("--region", required=True)
    parser.add_argument("--job-name")
    parser.add_argument("--job-arn")
    parser.add_argument("--role-arn")
    parser.add_argument("--dataset-s3")
    parser.add_argument("--output-s3")
    parser.add_argument("--model-id")
    parser.add_argument("--judge-model-id")
    args = parser.parse_args()

    needed = (["job_name", "role_arn", "dataset_s3", "output_s3", "model_id", "judge_model_id"]
              if args.action == "judge" else ["job_arn"])
    missing = [n for n in needed if not getattr(args, n)]
    if missing:
        parser.error("missing: " + ", ".join("--" + n.replace("_", "-") for n in missing))

    client = boto3.client("bedrock", region_name=args.region)
    if args.action == "judge":
        result = create_judge_job(client, args)
    elif args.action == "status":
        job = client.get_evaluation_job(jobIdentifier=args.job_arn)
        result = {"status": job["status"], "failures": job.get("failureMessages", [])}
    elif args.action == "stop":
        client.stop_evaluation_job(jobIdentifier=args.job_arn)
        result = {"stopping": args.job_arn}
    else:
        result = client.batch_delete_evaluation_job(jobIdentifiers=[args.job_arn])
        result.pop("ResponseMetadata", None)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
