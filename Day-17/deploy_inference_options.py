"""Deploy one model four ways: real-time, serverless, asynchronous and batch transform.

Every subcommand creates billable resources. Run the `cleanup` subcommand when finished.
"""
import argparse

import boto3


def create_model(sm, args):
    sm.create_model(
        ModelName=f"{args.prefix}-model",
        ExecutionRoleArn=args.role_arn,
        PrimaryContainer={"Image": args.image_uri, "ModelDataUrl": args.model_data_url},
    )
    print(f"Created model {args.prefix}-model")


def create_endpoint(sm, name, config):
    sm.create_endpoint_config(EndpointConfigName=name, **config)
    sm.create_endpoint(EndpointName=name, EndpointConfigName=name)
    sm.get_waiter("endpoint_in_service").wait(EndpointName=name)
    print(f"Endpoint {name} is InService")


def realtime(sm, args):
    name = f"{args.prefix}-realtime"
    config = {
        "ProductionVariants": [{
            "VariantName": "AllTraffic",
            "ModelName": f"{args.prefix}-model",
            "InstanceType": args.instance_type,
            "InitialInstanceCount": args.instance_count,
            "InitialVariantWeight": 1.0,
            "ContainerStartupHealthCheckTimeoutInSeconds": 600,
            "ModelDataDownloadTimeoutInSeconds": 600,
            "RoutingConfig": {"RoutingStrategy": "LEAST_OUTSTANDING_REQUESTS"},
        }],
        "DataCaptureConfig": {
            "EnableCapture": True,
            "InitialSamplingPercentage": 20,
            "DestinationS3Uri": f"{args.output_s3.rstrip('/')}/capture/",
            "CaptureOptions": [{"CaptureMode": "Input"}, {"CaptureMode": "Output"}],
        },
    }
    create_endpoint(sm, name, config)

    aas = boto3.client("application-autoscaling", region_name=args.region)
    resource_id = f"endpoint/{name}/variant/AllTraffic"
    dimension = "sagemaker:variant:DesiredInstanceCount"
    aas.register_scalable_target(
        ServiceNamespace="sagemaker", ResourceId=resource_id, ScalableDimension=dimension,
        MinCapacity=args.instance_count, MaxCapacity=args.max_capacity,
    )
    aas.put_scaling_policy(
        PolicyName=f"{name}-invocations", ServiceNamespace="sagemaker", ResourceId=resource_id,
        ScalableDimension=dimension, PolicyType="TargetTrackingScaling",
        TargetTrackingScalingPolicyConfiguration={
            "TargetValue": args.target_invocations,
            "PredefinedMetricSpecification": {
                "PredefinedMetricType": "SageMakerVariantInvocationsPerInstance"
            },
            "ScaleInCooldown": 300,
            "ScaleOutCooldown": 60,
        },
    )


def serverless(sm, args):
    serverless_config = {"MemorySizeInMB": args.memory_mb, "MaxConcurrency": args.max_concurrency}
    if args.provisioned_concurrency:
        serverless_config["ProvisionedConcurrency"] = args.provisioned_concurrency
    create_endpoint(sm, f"{args.prefix}-serverless", {
        "ProductionVariants": [{
            "VariantName": "AllTraffic",
            "ModelName": f"{args.prefix}-model",
            "ServerlessConfig": serverless_config,
        }]
    })


def asynchronous(sm, args):
    name = f"{args.prefix}-async"
    base = args.output_s3.rstrip("/")
    output = {"S3OutputPath": f"{base}/async-out/", "S3FailurePath": f"{base}/async-failed/"}
    if args.success_topic_arn and args.error_topic_arn:
        output["NotificationConfig"] = {
            "SuccessTopic": args.success_topic_arn,
            "ErrorTopic": args.error_topic_arn,
        }
    create_endpoint(sm, name, {
        "ProductionVariants": [{
            "VariantName": "AllTraffic",
            "ModelName": f"{args.prefix}-model",
            "InstanceType": args.instance_type,
            "InitialInstanceCount": 1,
        }],
        "AsyncInferenceConfig": {
            "ClientConfig": {"MaxConcurrentInvocationsPerInstance": args.per_instance_concurrency},
            "OutputConfig": output,
        },
    })

    aas = boto3.client("application-autoscaling", region_name=args.region)
    cw = boto3.client("cloudwatch", region_name=args.region)
    resource_id = f"endpoint/{name}/variant/AllTraffic"
    dimension = "sagemaker:variant:DesiredInstanceCount"
    aas.register_scalable_target(
        ServiceNamespace="sagemaker", ResourceId=resource_id, ScalableDimension=dimension,
        MinCapacity=0, MaxCapacity=args.max_capacity,
    )
    # Scales between 1 and N instances (and down to 0) based on the queue per instance.
    aas.put_scaling_policy(
        PolicyName=f"{name}-backlog", ServiceNamespace="sagemaker", ResourceId=resource_id,
        ScalableDimension=dimension, PolicyType="TargetTrackingScaling",
        TargetTrackingScalingPolicyConfiguration={
            "TargetValue": 5.0,
            "CustomizedMetricSpecification": {
                "MetricName": "ApproximateBacklogSizePerInstance",
                "Namespace": "AWS/SageMaker",
                "Dimensions": [{"Name": "EndpointName", "Value": name}],
                "Statistic": "Average",
            },
            "ScaleInCooldown": 600,
            "ScaleOutCooldown": 120,
        },
    )
    # Target tracking cannot wake a fleet of zero; a step policy plus alarm does.
    policy = aas.put_scaling_policy(
        PolicyName=f"{name}-from-zero", ServiceNamespace="sagemaker", ResourceId=resource_id,
        ScalableDimension=dimension, PolicyType="StepScaling",
        StepScalingPolicyConfiguration={
            "AdjustmentType": "ChangeInCapacity",
            "MetricAggregationType": "Average",
            "Cooldown": 120,
            "StepAdjustments": [{"MetricIntervalLowerBound": 0, "ScalingAdjustment": 1}],
        },
    )
    cw.put_metric_alarm(
        AlarmName=f"{name}-backlog-without-capacity",
        Namespace="AWS/SageMaker", MetricName="HasBacklogWithoutCapacity",
        Dimensions=[{"Name": "EndpointName", "Value": name}],
        Statistic="Average", Period=60, EvaluationPeriods=2, DatapointsToAlarm=2,
        Threshold=1, ComparisonOperator="GreaterThanOrEqualToThreshold",
        TreatMissingData="missing", AlarmActions=[policy["PolicyARN"]],
    )
    if args.input_s3:
        runtime = boto3.client("sagemaker-runtime", region_name=args.region)
        response = runtime.invoke_endpoint_async(
            EndpointName=name, InputLocation=args.input_s3, ContentType=args.content_type,
            InvocationTimeoutSeconds=3600,
        )
        print("Result will be written to", response["OutputLocation"])


def batch(sm, args):
    job = f"{args.prefix}-batch-{args.job_suffix}"
    sm.create_transform_job(
        TransformJobName=job,
        ModelName=f"{args.prefix}-model",
        BatchStrategy="MultiRecord",
        MaxPayloadInMB=6,
        MaxConcurrentTransforms=4,
        ModelClientConfig={"InvocationsTimeoutInSeconds": 600, "InvocationsMaxRetries": 1},
        TransformInput={
            "DataSource": {"S3DataSource": {"S3DataType": "S3Prefix", "S3Uri": args.input_s3}},
            "ContentType": "text/csv",
            "SplitType": "Line",
        },
        TransformOutput={
            "S3OutputPath": f"{args.output_s3.rstrip('/')}/batch-out/",
            "Accept": "text/csv",
            "AssembleWith": "Line",
        },
        # Column 0 is a record ID: strip it before inference, join it back onto the output.
        DataProcessing={"InputFilter": "$[1:]", "JoinSource": "Input", "OutputFilter": "$[0,-1]"},
        TransformResources={"InstanceType": args.instance_type, "InstanceCount": args.instance_count},
    )
    sm.get_waiter("transform_job_completed_or_stopped").wait(TransformJobName=job)
    print(sm.describe_transform_job(TransformJobName=job)["TransformJobStatus"])


def cleanup(sm, args):
    aas = boto3.client("application-autoscaling", region_name=args.region)
    cw = boto3.client("cloudwatch", region_name=args.region)
    cw.delete_alarms(AlarmNames=[f"{args.prefix}-async-backlog-without-capacity"])
    for kind in ("realtime", "serverless", "async"):
        name = f"{args.prefix}-{kind}"
        if kind != "serverless":
            try:
                aas.deregister_scalable_target(
                    ServiceNamespace="sagemaker",
                    ResourceId=f"endpoint/{name}/variant/AllTraffic",
                    ScalableDimension="sagemaker:variant:DesiredInstanceCount",
                )
            except aas.exceptions.ObjectNotFoundException:
                print(f"No scalable target for {name}")
        for delete, key in ((sm.delete_endpoint, "EndpointName"),
                            (sm.delete_endpoint_config, "EndpointConfigName")):
            try:
                delete(**{key: name})
                print(f"Deleted {key} {name}")
            except sm.exceptions.ClientError as error:
                print(f"Skipped {key} {name}: {error.response['Error']['Message']}")
    try:
        sm.delete_model(ModelName=f"{args.prefix}-model")
    except sm.exceptions.ClientError as error:
        print(f"Skipped model: {error.response['Error']['Message']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["model", "realtime", "serverless", "async", "batch", "cleanup"])
    parser.add_argument("--region", required=True)
    parser.add_argument("--prefix", default="day17")
    parser.add_argument("--role-arn")
    parser.add_argument("--image-uri")
    parser.add_argument("--model-data-url")
    parser.add_argument("--output-s3")
    parser.add_argument("--input-s3")
    parser.add_argument("--content-type", default="text/csv")
    parser.add_argument("--instance-type", default="ml.m5.large")
    parser.add_argument("--instance-count", type=int, default=1)
    parser.add_argument("--max-capacity", type=int, default=3)
    parser.add_argument("--target-invocations", type=float, default=100.0,
                        help="Invocations per instance per minute; derive from a load test.")
    parser.add_argument("--memory-mb", type=int, default=2048, choices=[1024, 2048, 3072, 4096, 5120, 6144])
    parser.add_argument("--max-concurrency", type=int, default=5)
    parser.add_argument("--provisioned-concurrency", type=int, default=0)
    parser.add_argument("--per-instance-concurrency", type=int, default=4)
    parser.add_argument("--success-topic-arn")
    parser.add_argument("--error-topic-arn")
    parser.add_argument("--job-suffix", default="001")
    args = parser.parse_args()

    required = {
        "model": ["role_arn", "image_uri", "model_data_url"],
        "realtime": ["output_s3"],
        "async": ["output_s3"],
        "batch": ["input_s3", "output_s3"],
    }
    missing = [f"--{n.replace('_', '-')}" for n in required.get(args.action, []) if not getattr(args, n)]
    if missing:
        parser.error(f"{args.action} requires {', '.join(missing)}")

    sm = boto3.client("sagemaker", region_name=args.region)
    actions = {"model": create_model, "realtime": realtime, "serverless": serverless,
               "async": asynchronous, "batch": batch, "cleanup": cleanup}
    actions[args.action](sm, args)


if __name__ == "__main__":
    main()
