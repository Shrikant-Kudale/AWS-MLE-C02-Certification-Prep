"""Serve an LLM with a SageMaker Large Model Inference (LMI) container using the vLLM engine.

Creates a billable GPU endpoint. Run with `cleanup` afterwards.
"""
import argparse
import json

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


def build_environment(args):
    env = {
        "HF_MODEL_ID": args.model_id,  # Hugging Face ID or s3:// prefix of uncompressed weights
        "OPTION_TENSOR_PARALLEL_DEGREE": "max",
        "OPTION_MAX_MODEL_LEN": str(args.max_model_len),
    }
    if args.precision == "fp16":
        env["OPTION_DTYPE"] = "fp16"
    elif args.precision == "fp8":
        env["OPTION_QUANTIZE"] = "fp8"  # runtime quantization
    elif args.precision == "int8-bnb":
        env["OPTION_QUANTIZE"] = "bitsandbytes"
    # "prequantized": leave OPTION_QUANTIZE unset so vLLM reads the checkpoint's config
    # (for example an AWQ or GPTQ checkpoint).
    return env


def deploy(sm, args):
    sm.create_model(
        ModelName=args.name, ExecutionRoleArn=args.role_arn,
        PrimaryContainer={"Image": args.image_uri, "Environment": build_environment(args)},
    )
    sm.create_endpoint_config(
        EndpointConfigName=args.name,
        ProductionVariants=[{
            "VariantName": "AllTraffic", "ModelName": args.name,
            "InstanceType": args.instance_type, "InitialInstanceCount": 1,
            "ContainerStartupHealthCheckTimeoutInSeconds": 1800,
            "ModelDataDownloadTimeoutInSeconds": 1800,
            "RoutingConfig": {"RoutingStrategy": "LEAST_OUTSTANDING_REQUESTS"},
        }],
    )
    sm.create_endpoint(EndpointName=args.name, EndpointConfigName=args.name)
    sm.get_waiter("endpoint_in_service").wait(
        EndpointName=args.name, WaiterConfig={"Delay": 30, "MaxAttempts": 120})
    print("InService")


def invoke(args):
    runtime = boto3.client("sagemaker-runtime", region_name=args.region,
                           config=Config(read_timeout=120))
    body = {"inputs": args.prompt, "parameters": {"max_new_tokens": args.max_new_tokens}}
    response = runtime.invoke_endpoint(
        EndpointName=args.name, ContentType="application/json", Body=json.dumps(body))
    print(response["Body"].read().decode("utf-8"))


def cleanup(sm, args):
    for call, key in ((sm.delete_endpoint, "EndpointName"),
                      (sm.delete_endpoint_config, "EndpointConfigName"),
                      (sm.delete_model, "ModelName")):
        try:
            call(**{key: args.name})
            print(f"Deleted {key}")
        except ClientError as error:
            print(f"Skipped {key}: {error.response['Error']['Message']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["deploy", "invoke", "cleanup"])
    parser.add_argument("--region", required=True)
    parser.add_argument("--name", default="day19-lmi")
    parser.add_argument("--role-arn")
    parser.add_argument("--image-uri", help="Current LMI DLC URI for your Region.")
    parser.add_argument("--model-id")
    parser.add_argument("--instance-type", default="ml.g5.2xlarge")
    parser.add_argument("--precision", choices=["fp16", "fp8", "int8-bnb", "prequantized"], default="fp16")
    parser.add_argument("--max-model-len", type=int, default=4096)
    parser.add_argument("--prompt")
    parser.add_argument("--max-new-tokens", type=int, default=128)
    args = parser.parse_args()
    sm = boto3.client("sagemaker", region_name=args.region)
    if args.action == "deploy":
        if not (args.role_arn and args.image_uri and args.model_id):
            parser.error("deploy needs --role-arn, --image-uri and --model-id")
        deploy(sm, args)
    elif args.action == "invoke":
        if not args.prompt:
            parser.error("invoke needs --prompt")
        invoke(args)
    else:
        cleanup(sm, args)


if __name__ == "__main__":
    main()
