"""Invoke a Bedrock Agents Classic agent (with traces) or AgentCore Runtime and Memory."""
import argparse
import json
import uuid
from datetime import datetime, timezone

import boto3


def classic(args):
    client = boto3.client("bedrock-agent-runtime", region_name=args.region)
    session_id = args.session_id or str(uuid.uuid4())
    request = {
        "agentId": args.agent_id,
        "agentAliasId": args.alias_id,
        "sessionId": session_id,
        "inputText": args.prompt,
        "enableTrace": True,
        "endSession": False,
    }
    if args.memory_id:
        request["memoryId"] = args.memory_id
    response = client.invoke_agent(**request)
    answer = []
    for event in response["completion"]:
        if "chunk" in event:
            answer.append(event["chunk"]["bytes"].decode("utf-8"))
        elif "trace" in event:
            print("TRACE", json.dumps(event["trace"].get("trace", {}), default=str))
        elif "returnControl" in event:
            # Includes user-confirmation requests; the caller must respond via sessionState.
            print("RETURN_CONTROL", json.dumps(event["returnControl"], default=str))
    print("SESSION", session_id)
    print("ANSWER", "".join(answer))


def runtime(args):
    client = boto3.client("bedrock-agentcore", region_name=args.region)
    # Runtime session IDs must be at least 33 characters long.
    session_id = args.session_id or f"{uuid.uuid4()}-{uuid.uuid4().hex[:8]}"
    response = client.invoke_agent_runtime(
        agentRuntimeArn=args.runtime_arn,
        runtimeSessionId=session_id,
        contentType="application/json",
        payload=json.dumps({"prompt": args.prompt}).encode("utf-8"),
    )
    print("SESSION", session_id)
    print(response["response"].read().decode("utf-8"))


def stop_session(args):
    boto3.client("bedrock-agentcore", region_name=args.region).stop_runtime_session(
        agentRuntimeArn=args.runtime_arn, runtimeSessionId=args.session_id
    )
    print("Session stopped")


def remember(args):
    response = boto3.client("bedrock-agentcore", region_name=args.region).create_event(
        memoryId=args.memory_id,
        actorId=args.actor_id,
        sessionId=args.session_id,
        eventTimestamp=datetime.now(timezone.utc),
        payload=[{"conversational": {"role": "USER", "content": {"text": args.text}}}],
    )
    print(response["event"]["eventId"])


def recall(args):
    client = boto3.client("bedrock-agentcore", region_name=args.region)
    events = client.list_events(
        memoryId=args.memory_id, actorId=args.actor_id, sessionId=args.session_id,
        includePayloads=True,
    )
    print("SHORT_TERM", json.dumps(events["events"], default=str, indent=2))
    if args.namespace:
        # Long-term records exist only if the memory resource has an extraction strategy.
        records = client.retrieve_memory_records(
            memoryId=args.memory_id,
            namespace=args.namespace,
            searchCriteria={"searchQuery": args.query, "topK": 5},
        )
        print("LONG_TERM", json.dumps(records["memoryRecordSummaries"], default=str, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func):
        p = sub.add_parser(name)
        p.add_argument("--region", required=True)
        p.set_defaults(func=func)
        return p

    c = add("classic", classic)
    c.add_argument("--agent-id", required=True)
    c.add_argument("--alias-id", required=True)
    c.add_argument("--prompt", required=True)
    c.add_argument("--session-id")
    c.add_argument("--memory-id")

    r = add("runtime", runtime)
    r.add_argument("--runtime-arn", required=True)
    r.add_argument("--prompt", required=True)
    r.add_argument("--session-id")

    s = add("stop-session", stop_session)
    s.add_argument("--runtime-arn", required=True)
    s.add_argument("--session-id", required=True)

    for name, func in (("remember", remember), ("recall", recall)):
        m = add(name, func)
        m.add_argument("--memory-id", required=True)
        m.add_argument("--actor-id", required=True)
        m.add_argument("--session-id", required=True)
        if name == "remember":
            m.add_argument("--text", required=True)
        else:
            m.add_argument("--namespace", help="Long-term memory namespace")
            m.add_argument("--query", default="customer preferences")

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
