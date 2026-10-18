"""Multi-model endpoint, multi-container endpoint and inference components with boto3.

Creates billable endpoints. Finish with `cleanup --pattern <name>` for every pattern deployed.
"""
import argparse
import time

import boto3
from botocore.exceptions import ClientError


def endpoint_up(sm, name, **config):
    sm.create_endpoint_config(EndpointConfigName=name, **config)
    sm.create_endpoint(EndpointName=name, EndpointConfigName=name)
    sm.get_waiter("endpoint_in_service").wait(EndpointName=name)
    print(f"{name} InService")


def variant(model_name, instance_type):
    return {"VariantName": "AllTraffic", "ModelName": model_name,
            "InstanceType": instance_type, "InitialInstanceCount": 1}


def deploy_mme(sm, args):
    name = f"{args.prefix}-mme"
    sm.create_model(
        ModelName=name, ExecutionRoleArn=args.role_arn,
        PrimaryContainer={
            "Image": args.image_uri[0],
            "Mode": "MultiModel",
            "ModelDataUrl": args.model_data_url[0],  # S3 prefix holding many .tar.gz files
            "MultiModelConfig": {"ModelCacheSetting": "Enabled"},
        },
    )
    endpoint_up(sm, name, ProductionVariants=[variant(name, args.instance_type)])


def deploy_mce(sm, args):
    name = f"{args.prefix}-mce"
    containers = [
        {"ContainerHostname": f"container{i}", "Image": image, "ModelDataUrl": data}
        for i, (image, data) in enumerate(zip(args.image_uri, args.model_data_url), start=1)
    ]
    sm.create_model(
        ModelName=name, ExecutionRoleArn=args.role_arn, Containers=containers,
        InferenceExecutionConfig={"Mode": "Direct"},  # "Serial" builds a pipeline instead
    )
    endpoint_up(sm, name, ProductionVariants=[variant(name, args.instance_type)])


def wait_component(sm, name):
    while True:
        description = sm.describe_inference_component(InferenceComponentName=name)
        status = description["InferenceComponentStatus"]
        if status == "InService":
            return
        if status == "Failed":
            raise RuntimeError(description.get("FailureReason", f"{name} failed"))
        time.sleep(30)


def deploy_components(sm, args):
    name = f"{args.prefix}-ic"
    endpoint_up(
        sm, name,
        ExecutionRoleArn=args.role_arn,  # no ModelName in the variant
        ProductionVariants=[{
            "VariantName": "AllTraffic",
            "InstanceType": args.instance_type,
            "InitialInstanceCount": 1,
            "ManagedInstanceScaling": {"Status": "ENABLED", "MinInstanceCount": 0,
                                       "MaxInstanceCount": args.max_instances},
            "RoutingConfig": {"RoutingStrategy": "LEAST_OUTSTANDING_REQUESTS"},
        }],
    )
    for index, (image, data) in enumerate(zip(args.image_uri, args.model_data_url), start=1):
        component = f"{name}-{index}"
        resources = {"MinMemoryRequiredInMb": args.memory_mb}
        if args.accelerators:
            resources["NumberOfAcceleratorDevicesRequired"] = args.accelerators
        else:
            resources["NumberOfCpuCoresRequired"] = args.cpu_cores
        sm.create_inference_component(
            InferenceComponentName=component, EndpointName=name, VariantName="AllTraffic",
            Specification={
                "Container": {"Image": image, "ArtifactUrl": data},
                "ComputeResourceRequirements": resources,
            },
            RuntimeConfig={"CopyCount": 1},
        )
        wait_component(sm, component)
        enable_scale_to_zero(args, component)


def enable_scale_to_zero(args, component):
    aas = boto3.client("application-autoscaling", region_name=args.region)
    cw = boto3.client("cloudwatch", region_name=args.region)
    target = {"ServiceNamespace": "sagemaker",
              "ResourceId": f"inference-component/{component}",
              "ScalableDimension": "sagemaker:inference-component:DesiredCopyCount"}
    aas.register_scalable_target(MinCapacity=0, MaxCapacity=args.max_copies, **target)
    aas.put_scaling_policy(
        PolicyName=f"{component}-tracking", PolicyType="TargetTrackingScaling",
        TargetTrackingScalingPolicyConfiguration={
            "PredefinedMetricSpecification": {
                "PredefinedMetricType": "SageMakerInferenceComponentInvocationsPerCopy"},
            "TargetValue": args.target_per_copy,
            "ScaleInCooldown": 300, "ScaleOutCooldown": 60,
        }, **target)
    step = aas.put_scaling_policy(
        PolicyName=f"{component}-wake", PolicyType="StepScaling",
        StepScalingPolicyConfiguration={
            "AdjustmentType": "ChangeInCapacity", "MetricAggregationType": "Maximum",
            "Cooldown": 60,
            "StepAdjustments": [{"MetricIntervalLowerBound": 0, "ScalingAdjustment": 1}],
        }, **target)
    cw.put_metric_alarm(
        AlarmName=f"{component}-no-capacity", Namespace="AWS/SageMaker",
        MetricName="NoCapacityInvocationFailures",
        Dimensions=[{"Name": "InferenceComponentName", "Value": component}],
        Statistic="Sum", Period=60, EvaluationPeriods=1, DatapointsToAlarm=1,
        Threshold=1, ComparisonOperator="GreaterThanOrEqualToThreshold",
        TreatMissingData="notBreaching", AlarmActions=[step["PolicyARN"]])


def invoke(args):
    runtime = boto3.client("sagemaker-runtime", region_name=args.region)
    request = {"EndpointName": f"{args.prefix}-{args.pattern}",
               "ContentType": args.content_type, "Body": args.payload.encode("utf-8")}
    if args.pattern == "mme":
        request["TargetModel"] = args.target
    elif args.pattern == "mce":
        request["TargetContainerHostname"] = args.target
    else:
        request["InferenceComponentName"] = args.target
    print(runtime.invoke_endpoint(**request)["Body"].read().decode("utf-8"))


def cleanup(sm, args):
    name = f"{args.prefix}-{args.pattern}"
    if args.pattern == "ic":
        aas = boto3.client("application-autoscaling", region_name=args.region)
        cw = boto3.client("cloudwatch", region_name=args.region)
        pages = sm.get_paginator("list_inference_components").paginate(EndpointNameEquals=name)
        components = [c["InferenceComponentName"] for p in pages for c in p["InferenceComponents"]]
        for component in components:
            cw.delete_alarms(AlarmNames=[f"{component}-no-capacity"])
            try:
                aas.deregister_scalable_target(
                    ServiceNamespace="sagemaker",
                    ResourceId=f"inference-component/{component}",
                    ScalableDimension="sagemaker:inference-component:DesiredCopyCount")
            except aas.exceptions.ObjectNotFoundException:
                print(f"No scalable target for {component}")
            sm.delete_inference_component(InferenceComponentName=component)
        for component in components:
            wait_deleted(sm, component)
    for call, key in ((sm.delete_endpoint, "EndpointName"),
                      (sm.delete_endpoint_config, "EndpointConfigName"),
                      (sm.delete_model, "ModelName")):
        try:
            call(**{key: name})
            print(f"Deleted {key} {name}")
        except ClientError as error:
            print(f"Skipped {key}: {error.response['Error']['Message']}")


def wait_deleted(sm, name):
    while True:
        try:
            description = sm.describe_inference_component(InferenceComponentName=name)
        except ClientError as error:
            if "Could not find" in error.response["Error"]["Message"]:
                return
            raise
        if description["InferenceComponentStatus"] == "Failed":
            raise RuntimeError(description.get("FailureReason", f"Deleting {name} failed"))
        time.sleep(20)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["deploy", "invoke", "cleanup"])
    parser.add_argument("--pattern", required=True, choices=["mme", "mce", "ic"])
    parser.add_argument("--region", required=True)
    parser.add_argument("--prefix", default="day18")
    parser.add_argument("--role-arn")
    parser.add_argument("--image-uri", action="append", default=[], help="Repeat per container/component.")
    parser.add_argument("--model-data-url", action="append", default=[], help="Repeat, same order.")
    parser.add_argument("--instance-type", default="ml.m5.xlarge")
    parser.add_argument("--accelerators", type=int, default=0)
    parser.add_argument("--cpu-cores", type=int, default=1)
    parser.add_argument("--memory-mb", type=int, default=1024)
    parser.add_argument("--max-instances", type=int, default=2)
    parser.add_argument("--max-copies", type=int, default=4)
    parser.add_argument("--target-per-copy", type=float, default=50.0)
    parser.add_argument("--target", help="Model file, container hostname or component name.")
    parser.add_argument("--payload")
    parser.add_argument("--content-type", default="text/csv")
    args = parser.parse_args()

    sm = boto3.client("sagemaker", region_name=args.region)
    if args.action == "deploy":
        if not (args.role_arn and args.image_uri and len(args.image_uri) == len(args.model_data_url)):
            parser.error("deploy needs --role-arn and matching --image-uri/--model-data-url values")
        {"mme": deploy_mme, "mce": deploy_mce, "ic": deploy_components}[args.pattern](sm, args)
    elif args.action == "invoke":
        if not (args.target and args.payload):
            parser.error("invoke needs --target and --payload")
        invoke(args)
    else:
        cleanup(sm, args)


if __name__ == "__main__":
    main()
