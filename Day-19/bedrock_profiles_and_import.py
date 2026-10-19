"""Amazon Bedrock cross-Region inference profiles and Custom Model Import.

Inference and imported models incur charges. Use delete-profile and delete-model to clean up.
"""
import argparse
import json
import time

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


def list_profiles(bedrock, args):
    pages = bedrock.get_paginator("list_inference_profiles").paginate(typeEquals="SYSTEM_DEFINED")
    for page in pages:
        for profile in page["inferenceProfileSummaries"]:
            print(profile["inferenceProfileId"], profile["status"])


def show_profile(bedrock, args):
    profile = bedrock.get_inference_profile(inferenceProfileIdentifier=args.identifier)
    print("ARN:", profile["inferenceProfileArn"])
    for model in profile["models"]:
        print("Destination model:", model["modelArn"])


def create_app_profile(bedrock, args):
    """Application inference profile: tag-based cost tracking for one workload."""
    response = bedrock.create_inference_profile(
        inferenceProfileName=args.name,
        modelSource={"copyFrom": args.identifier},  # foundation model or system profile ARN
        tags=[{"key": "cost-center", "value": args.cost_center}],
    )
    print(response["inferenceProfileArn"])


def converse(bedrock, args):
    runtime = boto3.client("bedrock-runtime", region_name=args.region,
                           config=Config(retries={"max_attempts": 8, "mode": "adaptive"}))
    response = runtime.converse(
        modelId=args.identifier,  # profile ID or ARN
        messages=[{"role": "user", "content": [{"text": args.prompt}]}],
        inferenceConfig={"maxTokens": args.max_tokens},
    )
    print(response["output"]["message"]["content"])
    print(response["usage"])


def import_model(bedrock, args):
    job = bedrock.create_model_import_job(
        jobName=f"{args.name}-job",
        importedModelName=args.name,
        roleArn=args.role_arn,
        modelDataSource={"s3DataSource": {"s3Uri": args.s3_uri}},
    )
    while True:
        status = bedrock.get_model_import_job(jobIdentifier=job["jobArn"])
        if status["status"] != "InProgress":
            break
        time.sleep(60)
    if status["status"] != "Completed":
        raise RuntimeError(status.get("failureMessage", status["status"]))
    print(status["importedModelArn"])


def invoke_imported(bedrock, args):
    """The request body follows the imported model's own schema, so it comes from a file."""
    runtime = boto3.client("bedrock-runtime", region_name=args.region,
                           config=Config(read_timeout=300))
    with open(args.body_file, encoding="utf-8") as handle:
        body = json.dumps(json.load(handle))
    for attempt in range(10):
        try:
            response = runtime.invoke_model(modelId=args.identifier, body=body)
            print(response["body"].read().decode("utf-8"))
            return
        except ClientError as error:
            # An idle imported model may need time to be restored.
            if error.response["Error"]["Code"] != "ModelNotReadyException" or attempt == 9:
                raise
            time.sleep(30)


def delete_profile(bedrock, args):
    bedrock.delete_inference_profile(inferenceProfileIdentifier=args.identifier)


def delete_model(bedrock, args):
    bedrock.delete_imported_model(modelIdentifier=args.identifier)


ACTIONS = {
    "list-profiles": (list_profiles, []),
    "show-profile": (show_profile, ["identifier"]),
    "create-app-profile": (create_app_profile, ["identifier", "name", "cost_center"]),
    "converse": (converse, ["identifier", "prompt"]),
    "import-model": (import_model, ["name", "role_arn", "s3_uri"]),
    "invoke-imported": (invoke_imported, ["identifier", "body_file"]),
    "delete-profile": (delete_profile, ["identifier"]),
    "delete-model": (delete_model, ["identifier"]),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=sorted(ACTIONS))
    parser.add_argument("--region", required=True)
    for flag in ("identifier", "name", "cost-center", "prompt", "role-arn", "s3-uri", "body-file"):
        parser.add_argument(f"--{flag}")
    parser.add_argument("--max-tokens", type=int, default=256)
    args = parser.parse_args()
    function, required = ACTIONS[args.action]
    missing = [f"--{n.replace('_', '-')}" for n in required if not getattr(args, n)]
    if missing:
        parser.error(f"{args.action} requires {', '.join(missing)}")
    function(boto3.client("bedrock", region_name=args.region), args)


if __name__ == "__main__":
    main()
