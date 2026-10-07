"""Run a Glue Data Quality ruleset against a catalog table and gate on the result.

Exit codes: 0 all rules pass, 1 at least one rule failed or errored, 2 run did not complete.
"""
import argparse
import sys
import time

import boto3


def upsert_ruleset(glue, args):
    with open(args.ruleset_file, encoding="utf-8") as handle:
        ruleset = handle.read()
    try:
        glue.create_data_quality_ruleset(
            Name=args.ruleset_name, Ruleset=ruleset,
            TargetTable={"DatabaseName": args.database, "TableName": args.table},
        )
    except glue.exceptions.AlreadyExistsException:
        glue.update_data_quality_ruleset(Name=args.ruleset_name, Ruleset=ruleset)


def run(glue, args):
    upsert_ruleset(glue, args)
    options = {"CloudWatchMetricsEnabled": True}
    if args.results_s3:
        options["ResultsS3Prefix"] = args.results_s3
    run_id = glue.start_data_quality_ruleset_evaluation_run(
        DataSource={"GlueTable": {"DatabaseName": args.database, "TableName": args.table}},
        Role=args.role_arn,
        RulesetNames=[args.ruleset_name],
        NumberOfWorkers=args.workers,
        Timeout=args.timeout_minutes,
        AdditionalRunOptions=options,
    )["RunId"]
    print(f"Run {run_id} started")

    deadline = time.time() + args.timeout_minutes * 60 + 300
    while True:
        status = glue.get_data_quality_ruleset_evaluation_run(RunId=run_id)
        if status["Status"] in ("SUCCEEDED", "FAILED", "STOPPED", "TIMEOUT"):
            break
        if time.time() > deadline:
            print("Gave up waiting for the run")
            return 2
        time.sleep(20)

    if status["Status"] != "SUCCEEDED" or not status.get("ResultIds"):
        print(f"Run ended as {status['Status']}: {status.get('ErrorString', '')}")
        return 2

    failures = 0
    for result_id in status["ResultIds"]:
        result = glue.get_data_quality_result(ResultId=result_id)
        print(f"Score: {result.get('Score')}")
        for rule in result["RuleResults"]:
            print(f"  {rule['Result']:5} {rule.get('Description', rule['Name'])} "
                  f"{rule.get('EvaluationMessage', '')}")
            failures += rule["Result"] != "PASS"
    print("GATE PASSED" if failures == 0 else f"GATE FAILED: {failures} rules")
    return 0 if failures == 0 else 1


def delete(glue, args):
    glue.delete_data_quality_ruleset(Name=args.ruleset_name)
    print("Ruleset deleted")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    evaluate = commands.add_parser("run")
    evaluate.add_argument("--ruleset-file", required=True)
    evaluate.add_argument("--database", required=True)
    evaluate.add_argument("--table", required=True)
    evaluate.add_argument("--role-arn", required=True)
    evaluate.add_argument("--results-s3")
    evaluate.add_argument("--workers", type=int, default=2)
    evaluate.add_argument("--timeout-minutes", type=int, default=30)
    evaluate.set_defaults(handler=run)

    remove = commands.add_parser("delete")
    remove.set_defaults(handler=delete)

    for sub in (evaluate, remove):
        sub.add_argument("--ruleset-name", required=True)
        sub.add_argument("--region", required=True)

    args = parser.parse_args()
    try:
        code = args.handler(boto3.client("glue", region_name=args.region), args)
    except Exception as error:  # an infrastructure error must never look like a pass
        print(f"Error: {error}", file=sys.stderr)
        code = 2
    sys.exit(code)


if __name__ == "__main__":
    main()
