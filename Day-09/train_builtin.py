"""Launch SageMaker built-in algorithm training jobs (SageMaker Python SDK v2).

Subcommands: train, status, stop. Training instances terminate when a job ends;
no endpoint is created.
"""
import argparse
import json
from pathlib import Path

import boto3
import sagemaker
from sagemaker import image_uris
from sagemaker.estimator import Estimator
from sagemaker.inputs import TrainingInput
from sagemaker.jumpstart.estimator import JumpStartEstimator

MATRIX = json.loads((Path(__file__).parent / "algorithm_matrix.json").read_text())


def parse_hyperparameters(pairs):
    result = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator or not key:
            raise SystemExit(f"Hyperparameter must look like name=value, got: {pair}")
        result[key] = value
    return result


def build_channels(args, spec):
    distribution = spec.get("distribution", "FullyReplicated")
    channels = {
        "train": TrainingInput(
            args.train_s3, content_type=spec["content_type"], distribution=distribution
        )
    }
    if args.validation_s3:
        # DeepAR calls its evaluation channel "test"; the others use "validation".
        name = "test" if args.algorithm == "deepar" else "validation"
        channels[name] = TrainingInput(args.validation_s3, content_type=spec["content_type"])
    return channels


def train(args):
    spec = MATRIX[args.algorithm]
    hyperparameters = parse_hyperparameters(args.hp)
    missing = [k for k in spec["required_hyperparameters"] if k not in hyperparameters]
    if missing:
        raise SystemExit(f"Missing required hyperparameters for {args.algorithm}: {missing}")

    session = sagemaker.Session(boto_session=boto3.Session(region_name=args.region))
    common = {
        "role": args.role_arn,
        "instance_count": args.instance_count,
        "instance_type": args.instance_type or spec["default_instance_type"],
        "output_path": args.output_s3,
        "max_run": args.max_run,
        "sagemaker_session": session,
        "base_job_name": f"day09-{args.algorithm}",
        "tags": [{"Key": "project", "Value": "mla-day09"}],
    }
    if args.kms_key:
        common["output_kms_key"] = args.kms_key
        common["volume_kms_key"] = args.kms_key

    if spec["source"] == "builtin":
        image = image_uris.retrieve(
            framework=spec["framework"],
            region=args.region,
            version=args.algorithm_version or spec["default_version"],
        )
        estimator = Estimator(image_uri=image, hyperparameters=hyperparameters, **common)
        channels = build_channels(args, spec)
    else:
        estimator = JumpStartEstimator(
            model_id=args.model_id or spec["model_id"],
            hyperparameters=hyperparameters or None,
            **common,
        )
        # JumpStart tabular models take S3 prefixes; see the model's data layout notes.
        channels = {"train": args.train_s3}
        if args.validation_s3:
            channels["validation"] = args.validation_s3

    estimator.fit(channels, wait=args.wait)
    print(estimator.latest_training_job.name)


def status(args):
    client = boto3.client("sagemaker", region_name=args.region)
    job = client.describe_training_job(TrainingJobName=args.job_name)
    print(json.dumps(
        {
            "status": job["TrainingJobStatus"],
            "secondary_status": job["SecondaryStatus"],
            "failure_reason": job.get("FailureReason"),
            "metrics": {m["MetricName"]: m["Value"] for m in job.get("FinalMetricDataList", [])},
            "model_artifacts": job.get("ModelArtifacts", {}).get("S3ModelArtifacts"),
        },
        indent=2,
    ))


def stop(args):
    boto3.client("sagemaker", region_name=args.region).stop_training_job(
        TrainingJobName=args.job_name
    )
    print(f"Stop requested for {args.job_name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    t = sub.add_parser("train")
    t.add_argument("--algorithm", required=True, choices=sorted(MATRIX))
    t.add_argument("--role-arn", required=True)
    t.add_argument("--region", required=True)
    t.add_argument("--train-s3", required=True)
    t.add_argument("--validation-s3")
    t.add_argument("--output-s3", required=True)
    t.add_argument("--instance-type")
    t.add_argument("--instance-count", type=int, default=1)
    t.add_argument("--algorithm-version", help="Container version for built-in algorithms")
    t.add_argument("--model-id", help="Override the JumpStart model ID")
    t.add_argument("--max-run", type=int, default=3600)
    t.add_argument("--kms-key")
    t.add_argument("--hp", action="append", default=[], help="name=value, repeatable")
    t.add_argument("--wait", action="store_true")
    t.set_defaults(func=train)

    for name, func in (("status", status), ("stop", stop)):
        p = sub.add_parser(name)
        p.add_argument("--job-name", required=True)
        p.add_argument("--region", required=True)
        p.set_defaults(func=func)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
