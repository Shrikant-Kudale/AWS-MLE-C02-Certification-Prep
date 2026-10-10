"""Compare Bedrock models on your own prompts with Converse / ConverseStream.

Prompts file (JSON Lines): {"id": "...", "prompt": "...", "expected_substring": "..."}
Prices file (optional JSON): {"<model-id>": {"input_per_1k": n, "output_per_1k": n}}
"""
import argparse
import json
import math
import time

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


def percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(pct / 100 * len(ordered)) - 1)
    return round(ordered[index], 1)


def call_converse(client, request):
    started = time.perf_counter()
    response = client.converse(**request)
    elapsed = (time.perf_counter() - started) * 1000
    text = "".join(
        block.get("text", "") for block in response["output"]["message"]["content"]
    )
    return {
        "text": text,
        "stop_reason": response["stopReason"],
        "usage": response["usage"],
        "latency_ms": elapsed,
        "ttft_ms": None,
    }


def call_converse_stream(client, request):
    started = time.perf_counter()
    response = client.converse_stream(**request)
    parts, usage, stop_reason, ttft = [], {}, None, None
    for event in response["stream"]:
        if "contentBlockDelta" in event:
            delta = event["contentBlockDelta"]["delta"].get("text")
            if delta:
                if ttft is None:
                    ttft = (time.perf_counter() - started) * 1000
                parts.append(delta)
        elif "messageStop" in event:
            stop_reason = event["messageStop"]["stopReason"]
        elif "metadata" in event:
            usage = event["metadata"]["usage"]
    return {
        "text": "".join(parts),
        "stop_reason": stop_reason,
        "usage": usage,
        "latency_ms": (time.perf_counter() - started) * 1000,
        "ttft_ms": ttft,
    }


def evaluate_model(client, model_id, prompts, args, prices):
    invoke = call_converse_stream if args.stream else call_converse
    latencies, first_tokens, errors = [], [], []
    passed = scored = truncated = input_tokens = output_tokens = 0

    for item in prompts:
        request = {
            "modelId": model_id,
            "messages": [{"role": "user", "content": [{"text": item["prompt"]}]}],
            "inferenceConfig": {"maxTokens": args.max_tokens, "temperature": args.temperature},
        }
        if args.system:
            request["system"] = [{"text": args.system}]
        try:
            result = invoke(client, request)
        except ClientError as error:
            errors.append({"id": item.get("id"), "code": error.response["Error"]["Code"],
                           "message": error.response["Error"]["Message"]})
            continue
        latencies.append(result["latency_ms"])
        if result["ttft_ms"] is not None:
            first_tokens.append(result["ttft_ms"])
        input_tokens += result["usage"].get("inputTokens", 0)
        output_tokens += result["usage"].get("outputTokens", 0)
        truncated += result["stop_reason"] == "max_tokens"
        expected = item.get("expected_substring")
        if expected:
            scored += 1
            passed += expected.lower() in result["text"].lower()

    summary = {
        "model_id": model_id,
        "completed": len(latencies),
        "errors": errors,
        "pass_rate": round(passed / scored, 3) if scored else None,
        "truncated": truncated,
        "latency_ms_p50": percentile(latencies, 50),
        "latency_ms_p95": percentile(latencies, 95),
        "ttft_ms_p50": percentile(first_tokens, 50),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }
    price = prices.get(model_id)
    if price:
        cost = (input_tokens * price["input_per_1k"] + output_tokens * price["output_per_1k"]) / 1000
        summary["estimated_cost"] = round(cost, 6)
        summary["cost_per_passed_prompt"] = round(cost / passed, 6) if passed else None
    return summary


def describe_lifecycle(region, model_id):
    """Return lifecycle details for base model IDs; profile IDs and ARNs may not resolve."""
    try:
        details = boto3.client("bedrock", region_name=region).get_foundation_model(
            modelIdentifier=model_id
        )["modelDetails"]
    except ClientError as error:
        return {"lookup_error": error.response["Error"]["Code"]}
    return {
        "lifecycle": details.get("modelLifecycle", {}).get("status"),
        "input_modalities": details.get("inputModalities"),
        "streaming": details.get("responseStreamingSupported"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", required=True)
    parser.add_argument("--model-id", action="append", required=True,
                        help="Model or inference profile ID; repeatable")
    parser.add_argument("--prompts", required=True)
    parser.add_argument("--prices")
    parser.add_argument("--system")
    parser.add_argument("--max-tokens", type=int, default=300)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()

    with open(args.prompts, encoding="utf-8") as handle:
        prompts = [json.loads(line) for line in handle if line.strip()]
    prices = {}
    if args.prices:
        with open(args.prices, encoding="utf-8") as handle:
            prices = json.load(handle)

    client = boto3.client(
        "bedrock-runtime",
        region_name=args.region,
        config=Config(retries={"max_attempts": 8, "mode": "adaptive"}, read_timeout=300),
    )
    report = []
    for model_id in args.model_id:
        summary = evaluate_model(client, model_id, prompts, args, prices)
        summary["model_card"] = describe_lifecycle(args.region, model_id)
        report.append(summary)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
