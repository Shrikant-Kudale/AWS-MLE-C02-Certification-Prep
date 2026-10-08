"""Validate prompt-completion JSONL: schema, duplicates, conflicts, leakage, safety."""
import argparse
import json

import boto3


def normalize(text):
    return " ".join(text.lower().split())


def load(path):
    records, errors = [], []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            try:
                item = json.loads(line)
                prompt, completion = item["prompt"].strip(), item["completion"].strip()
                if not prompt or not completion:
                    raise ValueError("empty field")
                records.append((number, prompt, completion))
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                errors.append(f"{path}:{number}: invalid record ({error})")
    return records, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", required=True)
    parser.add_argument("--validation")
    parser.add_argument("--region")
    parser.add_argument("--guardrail-id")
    parser.add_argument("--guardrail-version")
    args = parser.parse_args()
    if args.guardrail_id and not (args.region and args.guardrail_version):
        parser.error("--guardrail-id needs --region and --guardrail-version")

    train, issues = load(args.train)
    answers = {}
    for number, prompt, completion in train:
        seen = answers.setdefault(normalize(prompt), set())
        if normalize(completion) in seen:
            issues.append(f"train:{number}: duplicate pair")
        elif seen:
            issues.append(f"train:{number}: same prompt, different completion")
        seen.add(normalize(completion))

    everything = list(train)
    if args.validation:
        validation, errors = load(args.validation)
        issues += errors
        issues += [f"validation:{n}: prompt also in training"
                   for n, p, _ in validation if normalize(p) in answers]
        everything += validation

    if args.guardrail_id:
        runtime = boto3.client("bedrock-runtime", region_name=args.region)
        for number, prompt, completion in everything:
            for source, text in (("INPUT", prompt), ("OUTPUT", completion)):
                result = runtime.apply_guardrail(
                    guardrailIdentifier=args.guardrail_id,
                    guardrailVersion=args.guardrail_version,
                    source=source,
                    content=[{"text": {"text": text}}],
                )
                if result["action"] == "GUARDRAIL_INTERVENED":
                    issues.append(f"record {number} ({source}): guardrail intervened")

    print("\n".join(issues) or "No issues found.")
    raise SystemExit(1 if issues else 0)


if __name__ == "__main__":
    main()
