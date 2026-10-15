"""Bedrock model customization, custom model deployment and cleanup."""
import argparse
import json

import boto3


def client_for(args):
    return boto3.client("bedrock", region_name=args.region)


def train(args):
    request = {
        "jobName": args.job_name,
        "customModelName": args.model_name,
        "roleArn": args.role_arn,
        "baseModelIdentifier": args.base_model,
        "customizationType": args.type,
        "trainingDataConfig": {"s3Uri": args.train_s3},
        "outputDataConfig": {"s3Uri": args.output_s3},
    }
    if args.validation_s3:
        request["validationDataConfig"] = {"validators": [{"s3Uri": args.validation_s3}]}
    if args.hp:
        request["hyperParameters"] = dict(item.split("=", 1) for item in args.hp)
    if args.type == "DISTILLATION":
        if not args.teacher_model:
            raise SystemExit("--teacher-model is required for distillation")
        request["customizationConfig"] = {
            "distillationConfig": {
                "teacherModelConfig": {
                    "teacherModelIdentifier": args.teacher_model,
                    "maxResponseLengthForInference": args.max_response_length,
                }
            }
        }
    if args.kms_key:
        request["customModelKmsKeyId"] = args.kms_key
    print(client_for(args).create_model_customization_job(**request)["jobArn"])


def status(args):
    job = client_for(args).get_model_customization_job(jobIdentifier=args.job_name)
    keys = ("status", "failureMessage", "outputModelArn", "trainingMetrics", "validationMetrics")
    print(json.dumps({k: job.get(k) for k in keys}, indent=2, default=str))


def stop(args):
    client_for(args).stop_model_customization_job(jobIdentifier=args.job_name)
    print("Stop requested")


def deploy(args):
    response = client_for(args).create_custom_model_deployment(
        modelDeploymentName=args.deployment_name, modelArn=args.model_arn
    )
    print(response["customModelDeploymentArn"])


def provision(args):
    # No commitmentDuration means no-commitment hourly billing where supported.
    response = client_for(args).create_provisioned_model_throughput(
        provisionedModelName=args.deployment_name,
        modelId=args.model_arn,
        modelUnits=args.model_units,
    )
    print(response["provisionedModelArn"])


def deployment_status(args):
    client = client_for(args)
    if ":provisioned-model/" in args.arn:
        result = client.get_provisioned_model_throughput(provisionedModelId=args.arn)
    else:
        result = client.get_custom_model_deployment(customModelDeploymentIdentifier=args.arn)
    result.pop("ResponseMetadata", None)
    print(json.dumps(result, indent=2, default=str))


def invoke(args):
    runtime = boto3.client("bedrock-runtime", region_name=args.region)
    response = runtime.converse(
        modelId=args.arn,
        messages=[{"role": "user", "content": [{"text": args.prompt}]}],
        inferenceConfig={"maxTokens": 300, "temperature": 0.0},
    )
    print("".join(b.get("text", "") for b in response["output"]["message"]["content"]))


def delete_deployment(args):
    client_for(args).delete_custom_model_deployment(customModelDeploymentIdentifier=args.arn)
    print("Deployment deletion started")


def delete_provisioned(args):
    client_for(args).delete_provisioned_model_throughput(provisionedModelId=args.arn)
    print("Provisioned Throughput deleted")


def delete_model(args):
    client_for(args).delete_custom_model(modelIdentifier=args.model_arn)
    print("Custom model deleted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, *required):
        p = sub.add_parser(name)
        p.add_argument("--region", required=True)
        for option in required:
            p.add_argument(option, required=True)
        p.set_defaults(func=func)
        return p

    t = add("train", train, "--job-name", "--model-name", "--role-arn", "--base-model",
            "--train-s3", "--output-s3")
    t.add_argument("--type", default="FINE_TUNING",
                   choices=["FINE_TUNING", "CONTINUED_PRE_TRAINING", "DISTILLATION"])
    t.add_argument("--validation-s3")
    t.add_argument("--hp", action="append", default=[], help="name=value, repeatable")
    t.add_argument("--teacher-model")
    t.add_argument("--max-response-length", type=int, default=1000)
    t.add_argument("--kms-key")

    add("status", status, "--job-name")
    add("stop", stop, "--job-name")
    add("deploy", deploy, "--model-arn", "--deployment-name")
    p = add("provision", provision, "--model-arn", "--deployment-name")
    p.add_argument("--model-units", type=int, default=1)
    add("deployment-status", deployment_status, "--arn")
    add("invoke", invoke, "--arn", "--prompt")
    add("delete-deployment", delete_deployment, "--arn")
    add("delete-provisioned", delete_provisioned, "--arn")
    add("delete-model", delete_model, "--model-arn")

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
