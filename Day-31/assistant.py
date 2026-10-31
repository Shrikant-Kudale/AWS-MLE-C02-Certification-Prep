"""Capstone app: endpoint score + knowledge base retrieval + guarded generation."""
import argparse

import boto3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("region", "endpoint", "features", "knowledge-base-id", "model-id",
                   "guardrail-id", "guardrail-version", "question"):
        parser.add_argument(f"--{option}", required=True)
    args = parser.parse_args()
    session = boto3.Session(region_name=args.region)

    scored = session.client("sagemaker-runtime").invoke_endpoint(
        EndpointName=args.endpoint, ContentType="text/csv", Body=args.features)
    score = float(scored["Body"].read().decode().strip().split(",")[0])

    found = session.client("bedrock-agent-runtime").retrieve(
        knowledgeBaseId=args.knowledge_base_id,
        retrievalQuery={"text": args.question})["retrievalResults"]
    if not found:
        raise SystemExit("No supporting documents found; not answering.")
    context = "\n\n".join(item["content"]["text"] for item in found
                          if item["content"].get("text"))

    response = session.client("bedrock-runtime").converse(
        modelId=args.model_id,
        system=[{"text": "Answer only from the supplied policy text. "
                         "Say so if it does not contain the answer."}],
        messages=[{"role": "user", "content": [
            {"guardContent": {"text": {"text": context,
                                       "qualifiers": ["grounding_source"]}}},
            {"text": f"Churn probability: {score:.3f}"},
            {"guardContent": {"text": {"text": args.question, "qualifiers": ["query"]}}},
        ]}],
        inferenceConfig={"maxTokens": 500, "temperature": 0.0},
        guardrailConfig={"guardrailIdentifier": args.guardrail_id,
                         "guardrailVersion": args.guardrail_version, "trace": "enabled"},
    )
    print(f"Score: {score:.3f}")
    print(f"Stop reason: {response['stopReason']}")
    for block in response["output"]["message"]["content"]:
        print(block.get("text", ""))


if __name__ == "__main__":
    main()
