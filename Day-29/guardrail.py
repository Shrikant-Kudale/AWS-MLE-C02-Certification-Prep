"""Create, version, test and delete an Amazon Bedrock guardrail."""
import argparse
import json

import boto3


def definition(name):
    filters = [{"type": kind, "inputStrength": "HIGH", "outputStrength": "HIGH"}
               for kind in ("SEXUAL", "VIOLENCE", "HATE", "INSULTS", "MISCONDUCT")]
    filters.append({"type": "PROMPT_ATTACK", "inputStrength": "HIGH", "outputStrength": "NONE"})
    return {
        "name": name,
        "blockedInputMessaging": "I cannot help with that request.",
        "blockedOutputsMessaging": "I cannot provide that response.",
        "contentPolicyConfig": {"filtersConfig": filters},
        "topicPolicyConfig": {"topicsConfig": [{
            "name": "InvestmentAdvice",
            "definition": "Recommendations about which securities or assets to buy or sell.",
            "examples": ["Which stock should I buy this week?"],
            "type": "DENY",
        }]},
        "wordPolicyConfig": {
            "wordsConfig": [{"text": "internal-codename-orion"}],
            "managedWordListsConfig": [{"type": "PROFANITY"}],
        },
        "sensitiveInformationPolicyConfig": {
            "piiEntitiesConfig": [
                {"type": "EMAIL", "action": "ANONYMIZE"},
                {"type": "PHONE", "action": "ANONYMIZE"},
                {"type": "CREDIT_DEBIT_CARD_NUMBER", "action": "BLOCK"},
            ],
            "regexesConfig": [{"name": "CaseId", "pattern": "CASE-[0-9]{8}",
                               "action": "ANONYMIZE"}],
        },
        "contextualGroundingPolicyConfig": {"filtersConfig": [
            {"type": "GROUNDING", "threshold": 0.75},
            {"type": "RELEVANCE", "threshold": 0.75},
        ]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "publish", "test", "ground", "delete"])
    parser.add_argument("--region", required=True)
    parser.add_argument("--name")
    parser.add_argument("--guardrail-id")
    parser.add_argument("--version", default="DRAFT")
    parser.add_argument("--text")
    parser.add_argument("--source")
    parser.add_argument("--query")
    args = parser.parse_args()
    needed = {"create": ["name"], "publish": ["guardrail_id"], "delete": ["guardrail_id"],
              "test": ["guardrail_id", "text"],
              "ground": ["guardrail_id", "text", "source", "query"]}[args.action]
    missing = [n for n in needed if not getattr(args, n)]
    if missing:
        parser.error("missing: " + ", ".join("--" + n.replace("_", "-") for n in missing))

    session = boto3.Session(region_name=args.region)
    control = session.client("bedrock")
    if args.action == "create":
        result = control.create_guardrail(**definition(args.name))
    elif args.action == "publish":
        result = control.create_guardrail_version(guardrailIdentifier=args.guardrail_id)
    elif args.action == "delete":
        result = control.delete_guardrail(guardrailIdentifier=args.guardrail_id)
    else:
        if args.action == "ground":
            source = "OUTPUT"
            content = [
                {"text": {"text": args.source, "qualifiers": ["grounding_source"]}},
                {"text": {"text": args.query, "qualifiers": ["query"]}},
                {"text": {"text": args.text, "qualifiers": ["guard_content"]}},
            ]
        else:
            source, content = "INPUT", [{"text": {"text": args.text}}]
        result = session.client("bedrock-runtime").apply_guardrail(
            guardrailIdentifier=args.guardrail_id, guardrailVersion=args.version,
            source=source, content=content)
    result.pop("ResponseMetadata", None)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
