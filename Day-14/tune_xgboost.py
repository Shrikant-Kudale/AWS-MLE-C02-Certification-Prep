"""Run a SageMaker hyperparameter tuning job for built-in XGBoost (SDK v2)."""
import argparse
import json

import boto3
import sagemaker
from sagemaker import image_uris
from sagemaker.estimator import Estimator
from sagemaker.inputs import TrainingInput
from sagemaker.tuner import (
    ContinuousParameter,
    HyperbandStrategyConfig,
    HyperparameterTuner,
    IntegerParameter,
    StrategyConfig,
    WarmStartConfig,
    WarmStartTypes,
)

NUM_ROUND = 200


def start(args):
    session = sagemaker.Session(boto_session=boto3.Session(region_name=args.region))
    estimator = Estimator(
        image_uri=image_uris.retrieve("xgboost", args.region, version=args.xgboost_version),
        role=args.role_arn,
        instance_count=1,
        instance_type=args.instance_type,
        output_path=args.output_s3,
        max_run=args.max_run,
        sagemaker_session=session,
        hyperparameters={"objective": "binary:logistic", "eval_metric": "auc",
                         "num_round": NUM_ROUND},
    )
    ranges = {
        "eta": ContinuousParameter(0.001, 0.5, scaling_type="Logarithmic"),
        "lambda": ContinuousParameter(0.001, 100, scaling_type="Logarithmic"),
        "max_depth": IntegerParameter(2, 10),
        "subsample": ContinuousParameter(0.5, 1.0, scaling_type="Linear"),
    }
    settings = {
        "estimator": estimator,
        "objective_metric_name": "validation:auc",
        "objective_type": "Maximize",
        "hyperparameter_ranges": ranges,
        "strategy": args.strategy,
        "max_jobs": args.max_jobs,
        "max_parallel_jobs": args.max_parallel,
        "base_tuning_job_name": "day14-xgb",
        "random_seed": args.seed,
    }
    if args.strategy == "Hyperband":
        settings["early_stopping_type"] = "Off"
        settings["strategy_config"] = StrategyConfig(
            hyperband_strategy_config=HyperbandStrategyConfig(
                max_resource=NUM_ROUND, min_resource=20
            )
        )
    else:
        settings["early_stopping_type"] = "Auto"
    if args.parent_job:
        settings["warm_start_config"] = WarmStartConfig(
            warm_start_type=WarmStartTypes.TRANSFER_LEARNING, parents=set(args.parent_job)
        )

    tuner = HyperparameterTuner(**settings)
    tuner.fit(
        {
            "train": TrainingInput(args.train_s3, content_type="text/csv"),
            "validation": TrainingInput(args.validation_s3, content_type="text/csv"),
        },
        wait=False,
    )
    print(tuner.latest_tuning_job.name)


def status(args):
    job = boto3.client("sagemaker", region_name=args.region).describe_hyper_parameter_tuning_job(
        HyperParameterTuningJobName=args.tuning_job_name
    )
    print(json.dumps({
        "status": job["HyperParameterTuningJobStatus"],
        "counts": job["TrainingJobStatusCounters"],
        "best": job.get("BestTrainingJob"),
    }, indent=2, default=str))


def stop(args):
    boto3.client("sagemaker", region_name=args.region).stop_hyper_parameter_tuning_job(
        HyperParameterTuningJobName=args.tuning_job_name
    )
    print("Stop requested")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    s = sub.add_parser("start")
    s.add_argument("--region", required=True)
    s.add_argument("--role-arn", required=True)
    s.add_argument("--train-s3", required=True)
    s.add_argument("--validation-s3", required=True)
    s.add_argument("--output-s3", required=True)
    s.add_argument("--instance-type", default="ml.m5.xlarge")
    s.add_argument("--xgboost-version", default="1.7-1")
    s.add_argument("--strategy", choices=["Bayesian", "Random", "Hyperband"], default="Bayesian")
    s.add_argument("--max-jobs", type=int, default=12)
    s.add_argument("--max-parallel", type=int, default=2)
    s.add_argument("--max-run", type=int, default=1800)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--parent-job", action="append", help="Warm-start parent tuning job; repeatable")
    s.set_defaults(func=start)

    for name, func in (("status", status), ("stop", stop)):
        p = sub.add_parser(name)
        p.add_argument("--region", required=True)
        p.add_argument("--tuning-job-name", required=True)
        p.set_defaults(func=func)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
