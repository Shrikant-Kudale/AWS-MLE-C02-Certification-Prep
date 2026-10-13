"""Launch train_ddp.py with optional Managed Spot, report savings, or stop a job."""
import argparse
from pathlib import Path

import boto3
import sagemaker
from sagemaker.pytorch import PyTorch


def launch(args):
    if args.spot and (args.max_wait is None or args.max_wait < args.max_run):
        raise SystemExit("--spot requires --max-wait greater than or equal to --max-run")
    session = sagemaker.Session(boto_session=boto3.Session(region_name=args.region))
    settings = {
        "entry_point": "train_ddp.py",
        "source_dir": str(Path(__file__).parent),
        "role": args.role_arn,
        "framework_version": args.framework_version,
        "py_version": args.py_version,
        "instance_type": args.instance_type,
        "instance_count": args.instance_count,
        "output_path": args.output_s3,
        "checkpoint_s3_uri": args.checkpoint_s3,
        "checkpoint_local_path": "/opt/ml/checkpoints",
        "max_run": args.max_run,
        "max_retry_attempts": 2,
        "hyperparameters": {"epochs": args.epochs, "batch-size": args.batch_size},
        "metric_definitions": [{"Name": "train:loss", "Regex": r"train_loss=([0-9\.]+)"}],
        "sagemaker_session": session,
        "base_job_name": "day13-ddp",
    }
    if args.distribution == "torchrun":
        settings["distribution"] = {"torch_distributed": {"enabled": True}}
    elif args.distribution == "smddp":
        # Only supported on specific multi-GPU instance types and framework versions.
        settings["distribution"] = {"smdistributed": {"dataparallel": {"enabled": True}}}
    if args.spot:
        settings["use_spot_instances"] = True
        settings["max_wait"] = args.max_wait
    estimator = PyTorch(**settings)
    estimator.fit(wait=args.wait)
    print(estimator.latest_training_job.name)


def savings(args):
    job = boto3.client("sagemaker", region_name=args.region).describe_training_job(
        TrainingJobName=args.job_name
    )
    print("status:", job["TrainingJobStatus"], "/", job["SecondaryStatus"])
    training = job.get("TrainingTimeInSeconds")
    billable = job.get("BillableTimeInSeconds")
    if training and billable is not None:
        print(f"training={training}s billable={billable}s "
              f"savings={(1 - billable / training) * 100:.1f}%")
    else:
        print("Timing fields are not available yet")


def stop(args):
    boto3.client("sagemaker", region_name=args.region).stop_training_job(
        TrainingJobName=args.job_name
    )
    print("Stop requested")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("launch")
    p.add_argument("--region", required=True)
    p.add_argument("--role-arn", required=True)
    p.add_argument("--output-s3", required=True)
    p.add_argument("--checkpoint-s3", required=True)
    p.add_argument("--framework-version", required=True)
    p.add_argument("--py-version", required=True)
    p.add_argument("--instance-type", default="ml.g5.xlarge")
    p.add_argument("--instance-count", type=int, default=1)
    p.add_argument("--distribution", choices=["none", "torchrun", "smddp"], default="torchrun")
    p.add_argument("--epochs", type=int, default=5)
    p.add_argument("--batch-size", type=int, default=64)
    p.add_argument("--max-run", type=int, default=3600)
    p.add_argument("--max-wait", type=int)
    p.add_argument("--spot", action="store_true")
    p.add_argument("--wait", action="store_true")
    p.set_defaults(func=launch)

    for name, func in (("savings", savings), ("stop", stop)):
        s = sub.add_parser(name)
        s.add_argument("--region", required=True)
        s.add_argument("--job-name", required=True)
        s.set_defaults(func=func)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
