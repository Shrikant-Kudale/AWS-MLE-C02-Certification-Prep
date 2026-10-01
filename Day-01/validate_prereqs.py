"""Read-only validator for the Python environment and IAM prerequisites of this course.

Only list, get and IAM policy simulation APIs are called. Nothing is created or changed.
Exit code is 1 when any required check fails.
"""
import argparse
import json
import sys
from importlib import metadata

import boto3
from botocore.exceptions import BotoCoreError, ClientError, UnknownServiceError

MIN_PYTHON = (3, 9)
PACKAGES = ["boto3", "sagemaker", "pandas", "pyarrow", "psycopg", "opensearch-py", "kafka-python"]

# (label, service, operation, kwargs, required)
API_CHECKS = [
    ("S3 list buckets", "s3", "list_buckets", {}, True),
    ("SageMaker AI list domains", "sagemaker", "list_domains", {"MaxResults": 1}, True),
    ("Glue get databases", "glue", "get_databases", {"MaxResults": 1}, True),
    ("Athena list work groups", "athena", "list_work_groups", {"MaxResults": 1}, False),
    ("Kinesis list streams", "kinesis", "list_streams", {"Limit": 1}, False),
    ("Bedrock list foundation models", "bedrock", "list_foundation_models", {}, True),
    ("Bedrock list guardrails", "bedrock", "list_guardrails", {"maxResults": 1}, False),
    ("AgentCore list agent runtimes", "bedrock-agentcore-control", "list_agent_runtimes",
     {"maxResults": 1}, False),
    ("S3 Vectors list vector buckets", "s3vectors", "list_vector_buckets", {"maxResults": 1}, False),
]

SIMULATED_ACTIONS = ["s3:GetObject", "s3:PutObject", "logs:PutLogEvents", "ecr:GetDownloadUrlForLayer"]


def result(name, status, detail):
    return {"check": name, "status": status, "detail": detail}


def check_python():
    ok = sys.version_info >= MIN_PYTHON
    return result("Python version", "PASS" if ok else "FAIL", sys.version.split()[0])


def check_packages():
    results = []
    for package in PACKAGES:
        try:
            version = metadata.version(package)
        except metadata.PackageNotFoundError:
            results.append(result(f"Package {package}", "FAIL", "not installed"))
            continue
        status, detail = "PASS", version
        if package == "sagemaker" and version.split(".")[0] != "2":
            status, detail = "FAIL", f"{version}; this course pins sagemaker>=2,<3"
        results.append(result(f"Package {package}", status, detail))
    return results


def check_identity(session):
    try:
        identity = session.client("sts").get_caller_identity()
    except (ClientError, BotoCoreError) as error:
        return result("Caller identity", "FAIL", str(error)), None
    arn = identity["Arn"]
    if arn.endswith(":root"):
        return result("Caller identity", "FAIL", "root user in use; switch to a role"), identity
    if ":user/" in arn:
        return result("Caller identity", "WARN", f"{arn} is an IAM user; prefer temporary credentials"), identity
    return result("Caller identity", "PASS", arn), identity


def check_api(session, label, service, operation, kwargs, required):
    failure = "FAIL" if required else "WARN"
    try:
        client = session.client(service)
        getattr(client, operation)(**kwargs)
    except UnknownServiceError:
        return result(label, failure, "service unknown to this boto3 version; upgrade boto3")
    except ClientError as error:
        code = error.response["Error"]["Code"]
        return result(label, failure, f"{code}: {error.response['Error'].get('Message', '')}")
    except (BotoCoreError, AttributeError) as error:
        return result(label, failure, str(error))
    return result(label, "PASS", "call succeeded")


def check_execution_role(session, role_arn):
    iam = session.client("iam")
    role_name = role_arn.split("/")[-1]
    results = []
    try:
        role = iam.get_role(RoleName=role_name)["Role"]
    except (ClientError, BotoCoreError) as error:
        return [result("Execution role lookup", "FAIL", str(error))]

    trusted = set()
    for statement in role["AssumeRolePolicyDocument"].get("Statement", []):
        if statement.get("Effect") != "Allow":
            continue
        principal = statement.get("Principal", {})
        services = principal.get("Service", []) if isinstance(principal, dict) else []
        trusted.update([services] if isinstance(services, str) else services)
    status = "PASS" if "sagemaker.amazonaws.com" in trusted else "FAIL"
    results.append(result("Execution role trust", status, f"trusted services: {sorted(trusted)}"))

    try:
        # Without resource ARNs the simulation evaluates against "*", so a policy
        # scoped to specific resources is reported as a denial. Treat it as a hint.
        simulation = iam.simulate_principal_policy(
            PolicySourceArn=role["Arn"], ActionNames=SIMULATED_ACTIONS
        )
    except (ClientError, BotoCoreError) as error:
        results.append(result("Policy simulation", "WARN", str(error)))
        return results
    for evaluation in simulation["EvaluationResults"]:
        allowed = evaluation["EvalDecision"] == "allowed"
        results.append(result(
            f"Simulate {evaluation['EvalActionName']}",
            "PASS" if allowed else "WARN",
            evaluation["EvalDecision"],
        ))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", required=True)
    parser.add_argument("--profile")
    parser.add_argument("--execution-role-arn", help="SageMaker execution role to inspect")
    parser.add_argument("--json", action="store_true", help="print machine-readable output")
    args = parser.parse_args()

    results = [check_python(), *check_packages()]
    try:
        session = boto3.Session(profile_name=args.profile, region_name=args.region)
        identity_result, identity = check_identity(session)
    except BotoCoreError as error:
        identity_result, identity = result("AWS session", "FAIL", str(error)), None
    results.append(identity_result)

    if identity:
        results.extend(check_api(session, *check) for check in API_CHECKS)
        if args.execution_role_arn:
            results.extend(check_execution_role(session, args.execution_role_arn))

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for item in results:
            print(f"[{item['status']:4}] {item['check']}: {item['detail']}")

    sys.exit(1 if any(item["status"] == "FAIL" for item in results) else 0)


if __name__ == "__main__":
    main()
