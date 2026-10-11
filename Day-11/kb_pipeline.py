"""Manage an S3 data source on an existing Bedrock knowledge base and query it."""
import argparse
import json
import time

import boto3

CHUNKING = {
    "fixed": {
        "chunkingStrategy": "FIXED_SIZE",
        "fixedSizeChunkingConfiguration": {"maxTokens": 300, "overlapPercentage": 20},
    },
    "semantic": {
        "chunkingStrategy": "SEMANTIC",
        "semanticChunkingConfiguration": {
            "maxTokens": 300,
            "bufferSize": 1,
            "breakpointPercentileThreshold": 95,
        },
    },
    "hierarchical": {
        "chunkingStrategy": "HIERARCHICAL",
        "hierarchicalChunkingConfiguration": {
            "levelConfigurations": [{"maxTokens": 1500}, {"maxTokens": 300}],
            "overlapTokens": 60,
        },
    },
    "none": {"chunkingStrategy": "NONE"},
}


def create_source(args):
    client = boto3.client("bedrock-agent", region_name=args.region)
    s3_config = {"bucketArn": args.bucket_arn}
    if args.prefix:
        s3_config["inclusionPrefixes"] = [args.prefix]
    response = client.create_data_source(
        knowledgeBaseId=args.kb_id,
        name=args.name or f"day11-{args.strategy}",
        dataDeletionPolicy="DELETE",
        dataSourceConfiguration={"type": "S3", "s3Configuration": s3_config},
        vectorIngestionConfiguration={"chunkingConfiguration": CHUNKING[args.strategy]},
    )
    print(response["dataSource"]["dataSourceId"])


def ingest(args):
    client = boto3.client("bedrock-agent", region_name=args.region)
    job = client.start_ingestion_job(
        knowledgeBaseId=args.kb_id, dataSourceId=args.data_source_id
    )["ingestionJob"]
    deadline = time.time() + args.timeout
    while job["status"] in ("STARTING", "IN_PROGRESS", "STOPPING"):
        if time.time() > deadline:
            raise SystemExit(f"Timed out waiting for ingestion job {job['ingestionJobId']}")
        time.sleep(15)
        job = client.get_ingestion_job(
            knowledgeBaseId=args.kb_id,
            dataSourceId=args.data_source_id,
            ingestionJobId=job["ingestionJobId"],
        )["ingestionJob"]
    print(json.dumps(
        {"status": job["status"], "statistics": job.get("statistics"),
         "failureReasons": job.get("failureReasons")},
        indent=2, default=str,
    ))
    if job["status"] != "COMPLETE":
        raise SystemExit(1)


def search_configuration(args):
    config = {"numberOfResults": args.candidates}
    if args.search_type:
        config["overrideSearchType"] = args.search_type
    if args.filter_key:
        if args.filter_value is None:
            raise SystemExit("--filter-value is required with --filter-key")
        config["filter"] = {"equals": {"key": args.filter_key, "value": args.filter_value}}
    if args.reranker_arn:
        config["rerankingConfiguration"] = {
            "type": "BEDROCK_RERANKING_MODEL",
            "bedrockRerankingConfiguration": {
                "modelConfiguration": {"modelArn": args.reranker_arn},
                "numberOfRerankedResults": min(args.top, args.candidates),
            },
        }
    return config


def retrieve(args):
    client = boto3.client("bedrock-agent-runtime", region_name=args.region)
    response = client.retrieve(
        knowledgeBaseId=args.kb_id,
        retrievalQuery={"text": args.question},
        retrievalConfiguration={"vectorSearchConfiguration": search_configuration(args)},
    )
    for rank, result in enumerate(response["retrievalResults"], start=1):
        print(json.dumps({
            "rank": rank,
            "score": result.get("score"),
            "location": result.get("location"),
            "metadata": result.get("metadata"),
            "text": result["content"].get("text", "")[:400],
        }, default=str))


def ask(args):
    client = boto3.client("bedrock-agent-runtime", region_name=args.region)
    kb_config = {
        "knowledgeBaseId": args.kb_id,
        "modelArn": args.model_arn,
        "retrievalConfiguration": {"vectorSearchConfiguration": search_configuration(args)},
    }
    if args.decompose:
        kb_config["orchestrationConfiguration"] = {
            "queryTransformationConfiguration": {"type": "QUERY_DECOMPOSITION"}
        }
    request = {
        "input": {"text": args.question},
        "retrieveAndGenerateConfiguration": {
            "type": "KNOWLEDGE_BASE",
            "knowledgeBaseConfiguration": kb_config,
        },
    }
    if args.session_id:
        request["sessionId"] = args.session_id
    response = client.retrieve_and_generate(**request)
    sources = [
        reference.get("location")
        for citation in response.get("citations", [])
        for reference in citation.get("retrievedReferences", [])
    ]
    print(json.dumps({
        "answer": response["output"]["text"],
        "sessionId": response["sessionId"],
        "sources": sources,
    }, indent=2))


def delete_source(args):
    boto3.client("bedrock-agent", region_name=args.region).delete_data_source(
        knowledgeBaseId=args.kb_id, dataSourceId=args.data_source_id
    )
    print("Deletion started")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func):
        p = sub.add_parser(name)
        p.add_argument("--region", required=True)
        p.add_argument("--kb-id", required=True)
        p.set_defaults(func=func)
        return p

    c = add("create-source", create_source)
    c.add_argument("--bucket-arn", required=True)
    c.add_argument("--prefix")
    c.add_argument("--name")
    c.add_argument("--strategy", choices=sorted(CHUNKING), default="fixed")

    i = add("ingest", ingest)
    i.add_argument("--data-source-id", required=True)
    i.add_argument("--timeout", type=int, default=3600)

    for name, func in (("retrieve", retrieve), ("ask", ask)):
        q = add(name, func)
        q.add_argument("--question", required=True)
        q.add_argument("--search-type", choices=["HYBRID", "SEMANTIC"])
        q.add_argument("--filter-key")
        q.add_argument("--filter-value")
        q.add_argument("--candidates", type=int, default=20)
        q.add_argument("--top", type=int, default=5)
        q.add_argument("--reranker-arn")
        if name == "ask":
            q.add_argument("--model-arn", required=True,
                           help="Generation model or inference profile ARN")
            q.add_argument("--session-id")
            q.add_argument("--decompose", action="store_true")

    d = add("delete-source", delete_source)
    d.add_argument("--data-source-id", required=True)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
