"""Target tracking plus step scaling for a SageMaker endpoint variant."""
import argparse
import json

import boto3

NAMESPACE = "sagemaker"
DIMENSION = "sagemaker:variant:DesiredInstanceCount"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["apply", "status", "remove"])
    parser.add_argument("--region", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--variant", default="AllTraffic")
    parser.add_argument("--min-capacity", type=int, default=1)
    parser.add_argument("--max-capacity", type=int, default=4)
    parser.add_argument("--target", type=float, help="invocations per instance per minute")
    parser.add_argument("--concurrency-threshold", type=float)
    args = parser.parse_args()

    session = boto3.Session(region_name=args.region)
    scaling = session.client("application-autoscaling")
    watch = session.client("cloudwatch")
    resource = f"endpoint/{args.endpoint}/variant/{args.variant}"
    common = {"ServiceNamespace": NAMESPACE, "ResourceId": resource,
              "ScalableDimension": DIMENSION}
    alarm = f"{args.endpoint}-{args.variant}-concurrency-high"

    if args.action == "apply":
        if args.target is None or args.concurrency_threshold is None:
            parser.error("apply needs --target and --concurrency-threshold")
        scaling.register_scalable_target(
            MinCapacity=args.min_capacity, MaxCapacity=args.max_capacity, **common)
        scaling.put_scaling_policy(
            PolicyName="invocations-target", PolicyType="TargetTrackingScaling",
            TargetTrackingScalingPolicyConfiguration={
                "TargetValue": args.target,
                "PredefinedMetricSpecification": {
                    "PredefinedMetricType": "SageMakerVariantInvocationsPerInstance"},
                "ScaleOutCooldown": 60, "ScaleInCooldown": 300,
            }, **common)
        policy = scaling.put_scaling_policy(
            PolicyName="concurrency-step", PolicyType="StepScaling",
            StepScalingPolicyConfiguration={
                "AdjustmentType": "ChangeInCapacity", "Cooldown": 60,
                "MetricAggregationType": "Maximum",
                "StepAdjustments": [
                    {"MetricIntervalLowerBound": 0, "MetricIntervalUpperBound": 20,
                     "ScalingAdjustment": 1},
                    {"MetricIntervalLowerBound": 20, "ScalingAdjustment": 4},
                ],
            }, **common)
        watch.put_metric_alarm(
            AlarmName=alarm, Namespace="AWS/SageMaker",
            MetricName="ConcurrentRequestsPerModel",
            Dimensions=[{"Name": "EndpointName", "Value": args.endpoint},
                        {"Name": "VariantName", "Value": args.variant}],
            Statistic="Maximum", Period=60, EvaluationPeriods=1,
            Threshold=args.concurrency_threshold,
            ComparisonOperator="GreaterThanOrEqualToThreshold",
            TreatMissingData="notBreaching", AlarmActions=[policy["PolicyARN"]])
        print("Applied")
    elif args.action == "status":
        result = scaling.describe_scaling_activities(
            ServiceNamespace=NAMESPACE, ResourceId=resource, ScalableDimension=DIMENSION)
        print(json.dumps(result["ScalingActivities"], indent=2, default=str))
    else:
        watch.delete_alarms(AlarmNames=[alarm])
        scaling.deregister_scalable_target(**common)
        print("Removed scaling target, policies and alarm")


if __name__ == "__main__":
    main()
