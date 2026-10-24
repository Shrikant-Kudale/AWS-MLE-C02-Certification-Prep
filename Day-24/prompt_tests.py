"""Prompt regression tests against a Bedrock model; non-zero exit on failure."""
import argparse
import json

import boto3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--cases", required=True)
    args = parser.parse_args()

    with open(args.cases, encoding="utf-8") as handle:
        cases = json.load(handle)
    if not cases:
        raise SystemExit("No test cases supplied.")
    client = boto3.client("bedrock-runtime", region_name=args.region)
    failures = 0
    for index, case in enumerate(cases, 1):
        response = client.converse(
            modelId=args.model_id,
            messages=[{"role": "user", "content": [{"text": case["prompt"]}]}],
            inferenceConfig={"maxTokens": 500},
        )
        text = " ".join(block.get("text", "")
                        for block in response["output"]["message"]["content"]).lower()
        problems = [f"missing {t!r}" for t in case.get("must_include", []) if t.lower() not in text]
        problems += [f"forbidden {t!r}" for t in case.get("must_exclude", []) if t.lower() in text]
        failures += bool(problems)
        print(f"case {index}: {'FAIL ' + '; '.join(problems) if problems else 'PASS'}")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
