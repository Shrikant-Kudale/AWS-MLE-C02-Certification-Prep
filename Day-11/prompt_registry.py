"""Create, version, invoke and delete a Bedrock Prompt Management prompt."""
import argparse

import boto3

TEMPLATE = (
    "You are a field-service assistant. Answer only from the context.\n"
    "If the context is insufficient, say you do not know.\n\n"
    "Context:\n{{context}}\n\nQuestion: {{question}}"
)


def create(args):
    client = boto3.client("bedrock-agent", region_name=args.region)
    prompt = client.create_prompt(
        name=args.name,
        description="Grounded technician support prompt",
        defaultVariant="main",
        variants=[{
            "name": "main",
            "templateType": "TEXT",
            "modelId": args.model_id,
            "templateConfiguration": {
                "text": {
                    "text": TEMPLATE,
                    "inputVariables": [{"name": "context"}, {"name": "question"}],
                }
            },
            "inferenceConfiguration": {"text": {"temperature": 0.0, "maxTokens": 500}},
        }],
    )
    version = client.create_prompt_version(
        promptIdentifier=prompt["id"], description="Initial release"
    )
    print(f"prompt_id={prompt['id']}")
    print(f"version_arn={version['arn']}")


def invoke(args):
    runtime = boto3.client("bedrock-runtime", region_name=args.region)
    response = runtime.converse(
        modelId=args.prompt_arn,
        promptVariables={
            "context": {"text": args.context},
            "question": {"text": args.question},
        },
    )
    print("".join(b.get("text", "") for b in response["output"]["message"]["content"]))


def delete(args):
    # Omitting promptVersion deletes the prompt and all of its versions.
    boto3.client("bedrock-agent", region_name=args.region).delete_prompt(
        promptIdentifier=args.prompt_id
    )
    print("Deleted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("create")
    c.add_argument("--name", required=True)
    c.add_argument("--model-id", required=True)
    c.set_defaults(func=create)

    i = sub.add_parser("invoke")
    i.add_argument("--prompt-arn", required=True, help="Prompt version ARN")
    i.add_argument("--context", required=True)
    i.add_argument("--question", required=True)
    i.set_defaults(func=invoke)

    d = sub.add_parser("delete")
    d.add_argument("--prompt-id", required=True)
    d.set_defaults(func=delete)

    for p in (c, i, d):
        p.add_argument("--region", required=True)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
