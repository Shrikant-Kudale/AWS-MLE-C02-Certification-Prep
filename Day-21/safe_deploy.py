"""Safe model rollout: blue/green (all-at-once, canary, linear), weighted variants and shadow tests.

The endpoint and any shadow fleet are billable. Finish with `cleanup`.
"""
import argparse

import boto3
from botocore.exceptions import ClientError

VARIANT = "Primary"


def variant(name, model, args, weight=1.0, count=None):
    return {"VariantName": name, "ModelName": model, "InstanceType": args.instance_type,
            "InitialInstanceCount": count or args.instance_count, "InitialVariantWeight": weight}


def capture(args):
    return {"EnableCapture": True, "InitialSamplingPercentage": 100,
            "DestinationS3Uri": args.capture_s3,
            "CaptureOptions": [{"CaptureMode": "Input"}, {"CaptureMode": "Output"}]}


def wait(sm, endpoint):
    sm.get_waiter("endpoint_in_service").wait(
        EndpointName=endpoint, WaiterConfig={"Delay": 30, "MaxAttempts": 240})
    description = sm.describe_endpoint(EndpointName=endpoint)
    print(endpoint, description["EndpointStatus"], description["EndpointConfigName"])


def new_config(sm, args, suffix, **config):
    name = f"{args.endpoint}-{suffix}"
    sm.create_endpoint_config(EndpointConfigName=name, **config)
    return name


def create(sm, args):
    config = new_config(sm, args, args.suffix,
                        ProductionVariants=[variant(VARIANT, args.model, args)])
    sm.create_endpoint(EndpointName=args.endpoint, EndpointConfigName=config)
    wait(sm, args.endpoint)


def create_alarms(args):
    cw = boto3.client("cloudwatch", region_name=args.region)
    dimensions = [{"Name": "EndpointName", "Value": args.endpoint},
                  {"Name": "VariantName", "Value": VARIANT}]
    errors = f"{args.endpoint}-5xx"
    latency = f"{args.endpoint}-p99-latency"
    cw.put_metric_alarm(
        AlarmName=errors, Namespace="AWS/SageMaker", MetricName="Invocation5XXErrors",
        Dimensions=dimensions, Statistic="Sum", Period=60, EvaluationPeriods=1,
        Threshold=args.max_5xx, ComparisonOperator="GreaterThanThreshold",
        TreatMissingData="notBreaching")
    cw.put_metric_alarm(
        AlarmName=latency, Namespace="AWS/SageMaker", MetricName="ModelLatency",
        Dimensions=dimensions, ExtendedStatistic="p99", Period=60, EvaluationPeriods=2,
        Threshold=args.max_latency_ms * 1000,  # ModelLatency is reported in microseconds
        ComparisonOperator="GreaterThanThreshold", TreatMissingData="notBreaching")
    return [{"AlarmName": errors}, {"AlarmName": latency}]


def blue_green(sm, args):
    # Keep the variant name unchanged between old and new configurations.
    config = new_config(sm, args, args.suffix,
                        ProductionVariants=[variant(VARIANT, args.model, args)])
    routing = {"Type": args.strategy, "WaitIntervalInSeconds": args.bake_seconds}
    if args.strategy == "CANARY":
        routing["CanarySize"] = {"Type": "CAPACITY_PERCENT", "Value": args.step_percent}
    elif args.strategy == "LINEAR":
        routing["LinearStepSize"] = {"Type": "CAPACITY_PERCENT", "Value": args.step_percent}
    sm.update_endpoint(
        EndpointName=args.endpoint, EndpointConfigName=config,
        DeploymentConfig={
            "BlueGreenUpdatePolicy": {
                "TrafficRoutingConfiguration": routing,
                "TerminationWaitInSeconds": args.termination_wait,
                "MaximumExecutionTimeoutInSeconds": 14400,
            },
            "AutoRollbackConfiguration": {"Alarms": create_alarms(args)},
        })
    wait(sm, args.endpoint)
    active = sm.describe_endpoint(EndpointName=args.endpoint)["EndpointConfigName"]
    if active != config:
        raise SystemExit(f"Rolled back: endpoint still uses {active}")


def ab_test(sm, args):
    config = new_config(sm, args, args.suffix, ProductionVariants=[
        variant(VARIANT, args.model, args, weight=100 - args.challenger_percent),
        variant("Challenger", args.challenger_model, args, weight=args.challenger_percent),
    ])
    sm.update_endpoint(EndpointName=args.endpoint, EndpointConfigName=config)
    wait(sm, args.endpoint)


def shift(sm, args):
    sm.update_endpoint_weights_and_capacities(
        EndpointName=args.endpoint,
        DesiredWeightsAndCapacities=[
            {"VariantName": VARIANT, "DesiredWeight": 100 - args.challenger_percent},
            {"VariantName": "Challenger", "DesiredWeight": args.challenger_percent},
        ])
    wait(sm, args.endpoint)


def invoke(sm, args):
    runtime = boto3.client("sagemaker-runtime", region_name=args.region)
    request = {"EndpointName": args.endpoint, "ContentType": "text/csv",
               "Body": args.payload.encode("utf-8")}
    if args.target_variant:
        request["TargetVariant"] = args.target_variant
    response = runtime.invoke_endpoint(**request)
    print(response["InvokedProductionVariant"], response["Body"].read().decode("utf-8"))


def shadow(sm, args):
    """Mirror a sample of requests; only the production response returns to callers."""
    config = new_config(
        sm, args, args.suffix,
        ProductionVariants=[variant(VARIANT, args.model, args)],
        # Shadow weight divided by production weight sets the share of requests mirrored.
        ShadowProductionVariants=[variant("Shadow", args.challenger_model, args,
                                          weight=args.challenger_percent / 100)],
        DataCaptureConfig=capture(args))
    sm.update_endpoint(EndpointName=args.endpoint, EndpointConfigName=config)
    wait(sm, args.endpoint)


def cleanup(sm, args):
    cw = boto3.client("cloudwatch", region_name=args.region)
    cw.delete_alarms(AlarmNames=[f"{args.endpoint}-5xx", f"{args.endpoint}-p99-latency"])
    try:
        sm.delete_endpoint(EndpointName=args.endpoint)
        sm.get_waiter("endpoint_deleted").wait(EndpointName=args.endpoint)
    except ClientError as error:
        print(f"Endpoint: {error.response['Error']['Message']}")
    pages = sm.get_paginator("list_endpoint_configs").paginate(NameContains=args.endpoint)
    for page in pages:
        for item in page["EndpointConfigs"]:
            if item["EndpointConfigName"].startswith(f"{args.endpoint}-"):
                sm.delete_endpoint_config(EndpointConfigName=item["EndpointConfigName"])
                print("Deleted config", item["EndpointConfigName"])


ACTIONS = {
    "create": (create, ["model"]),
    "blue-green": (blue_green, ["model"]),
    "ab-test": (ab_test, ["model", "challenger_model"]),
    "shift": (shift, []),
    "invoke": (invoke, ["payload"]),
    "shadow": (shadow, ["model", "challenger_model", "capture_s3"]),
    "cleanup": (cleanup, []),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=sorted(ACTIONS))
    parser.add_argument("--region", required=True)
    parser.add_argument("--endpoint", default="day21-endpoint")
    parser.add_argument("--suffix", default="v1", help="Unique per new endpoint configuration.")
    parser.add_argument("--model", help="Existing SageMaker model name.")
    parser.add_argument("--challenger-model")
    parser.add_argument("--instance-type", default="ml.m5.large")
    parser.add_argument("--instance-count", type=int, default=4)
    parser.add_argument("--strategy", choices=["ALL_AT_ONCE", "CANARY", "LINEAR"], default="CANARY")
    parser.add_argument("--step-percent", type=int, default=25,
                        help="Canary: at most 50. Linear: 10 to 50.")
    parser.add_argument("--bake-seconds", type=int, default=600)
    parser.add_argument("--termination-wait", type=int, default=300)
    parser.add_argument("--max-5xx", type=float, default=1)
    parser.add_argument("--max-latency-ms", type=float, default=500)
    parser.add_argument("--challenger-percent", type=int, default=10)
    parser.add_argument("--target-variant")
    parser.add_argument("--payload")
    parser.add_argument("--capture-s3")
    args = parser.parse_args()
    function, required = ACTIONS[args.action]
    missing = [f"--{n.replace('_', '-')}" for n in required if not getattr(args, n)]
    if missing:
        parser.error(f"{args.action} requires {', '.join(missing)}")
    function(boto3.client("sagemaker", region_name=args.region), args)


if __name__ == "__main__":
    main()
