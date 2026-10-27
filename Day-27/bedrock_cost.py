"""Cost attribution, service tiers and batch inference on Amazon Bedrock."""
import argparse
import json
import tempfile
from urllib.parse import urlparse

import boto3

REQUIRED = {
    "profile-create": ["name", "source_arn", "team", "topic_arn"],
    "profile-delete": ["profile_id", "name"],
    "invoke": ["model_id", "prompt"],
    "batch-submit": ["model_id", "role_arn", "prompts", "s3_input", "s3_output", "name"],
    "batch-stop": ["job_arn"],
}


def profile_create(session, args):
    bedrock = session.client("bedrock")
    created = bedrock.create_inference_profile(
        inferenceProfileName=args.name, modelSource={"copyFrom": args.source_arn},
        tags=[{"key": "team", "value": args.team}])
    profile_id = created["inferenceProfileArn"].split("/")[-1]
    session.client("cloudwatch").put_metric_alarm(
        AlarmName=f"{args.name}-tokens", Namespace="AWS/Bedrock", MetricName="OutputTokenCount",
        Dimensions=[{"Name": "ModelId", "Value": profile_id}], Statistic="Sum", Period=3600,
        EvaluationPeriods=1, Threshold=args.hourly_token_limit,
        ComparisonOperator="GreaterThanThreshold", TreatMissingData="notBreaching",
        AlarmActions=[args.topic_arn])
    return created["inferenceProfileArn"]


def invoke(session, args):
    request = {"modelId": args.model_id,
               "messages": [{"role": "user", "content": [{"text": args.prompt}]}],
               "inferenceConfig": {"maxTokens": 300}}
    if args.tier:
        request["serviceTier"] = {"type": args.tier}
    response = session.client("bedrock-runtime").converse(**request)
    return {"output": response["output"], "usage": response["usage"]}


def batch_submit(session, args):
    parsed = urlparse(args.s3_input)
    if not parsed.path.endswith(".jsonl"):
        raise SystemExit("--s3-input must be a .jsonl object URI")
    with open(args.prompts, encoding="utf-8") as source, \
            tempfile.NamedTemporaryFile("w+", suffix=".jsonl", encoding="utf-8") as target:
        for index, line in enumerate(filter(str.strip, source)):
            target.write(json.dumps({
                "recordId": f"REC{index:08d}",
                "modelInput": {"messages": [
                    {"role": "user", "content": [{"text": line.strip()}]}]},
            }) + "\n")
        target.flush()
        session.client("s3").upload_file(target.name, parsed.netloc, parsed.path.lstrip("/"))
    job = session.client("bedrock").create_model_invocation_job(
        jobName=args.name, roleArn=args.role_arn, modelId=args.model_id,
        inputDataConfig={"s3InputDataConfig": {"s3Uri": args.s3_input}},
        outputDataConfig={"s3OutputDataConfig": {"s3Uri": args.s3_output}})
    return job["jobArn"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=sorted(REQUIRED))
    parser.add_argument("--region", required=True)
    for option in ("name", "source-arn", "team", "topic-arn", "profile-id", "model-id",
                   "prompt", "role-arn", "prompts", "s3-input", "s3-output", "job-arn"):
        parser.add_argument(f"--{option}")
    parser.add_argument("--tier", choices=["priority", "default", "flex"])
    parser.add_argument("--hourly-token-limit", type=float, default=100000)
    args = parser.parse_args()
    missing = [n for n in REQUIRED[args.action] if not getattr(args, n)]
    if missing:
        parser.error("missing: " + ", ".join("--" + n.replace("_", "-") for n in missing))

    session = boto3.Session(region_name=args.region)
    if args.action == "profile-create":
        result = profile_create(session, args)
    elif args.action == "profile-delete":
        session.client("cloudwatch").delete_alarms(AlarmNames=[f"{args.name}-tokens"])
        session.client("bedrock").delete_inference_profile(
            inferenceProfileIdentifier=args.profile_id)
        result = "deleted"
    elif args.action == "invoke":
        result = invoke(session, args)
    elif args.action == "batch-submit":
        result = batch_submit(session, args)
    else:
        session.client("bedrock").stop_model_invocation_job(jobIdentifier=args.job_arn)
        result = "stopping"
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
