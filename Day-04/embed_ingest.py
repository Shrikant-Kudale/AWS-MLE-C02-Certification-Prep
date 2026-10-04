"""Embed text and images with a Bedrock multimodal embedding model and load a vector store.

Sinks: Amazon S3 Vectors, PostgreSQL with pgvector, or an OpenSearch Serverless index.
The request body follows the Amazon Nova multimodal embeddings schema.
"""
import argparse
import base64
import json
import math
import os

import boto3
from botocore.config import Config

DIMENSION = 1024
S3V_BATCH = 100
IMAGE_FORMATS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp"}


def normalize(vector):
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        raise ValueError("zero vector returned by model")
    return [value / norm for value in vector]


def embed(runtime, model_id, purpose, text=None, image_path=None):
    params = {"embeddingPurpose": purpose, "embeddingDimension": DIMENSION}
    if image_path:
        extension = os.path.splitext(image_path)[1].lower()
        if extension not in IMAGE_FORMATS:
            raise ValueError(f"unsupported image type: {extension}")
        with open(image_path, "rb") as handle:
            data = base64.b64encode(handle.read()).decode("ascii")
        params["image"] = {"format": IMAGE_FORMATS[extension], "source": {"bytes": data}}
    else:
        # NONE makes over-long input fail loudly; chunk documents before ingestion.
        params["text"] = {"truncationMode": "NONE", "value": text}
    body = {
        "schemaVersion": "nova-multimodal-embed-v1",
        "taskType": "SINGLE_EMBEDDING",
        "singleEmbeddingParams": params,
    }
    response = runtime.invoke_model(
        modelId=model_id, body=json.dumps(body),
        contentType="application/json", accept="application/json",
    )
    payload = json.loads(response["body"].read())
    return normalize(payload["embeddings"][0]["embedding"])


def read_manifest(path):
    base = os.path.dirname(os.path.abspath(path))
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            item = json.loads(line)
            if item.get("modality") not in ("text", "image") or not item.get("id"):
                raise ValueError(f"line {number}: need id and modality of text or image")
            if item["modality"] == "image":
                item["path"] = os.path.join(base, item["path"])
            yield item


def embedded_records(session, args):
    runtime = session.client("bedrock-runtime", config=Config(retries={"max_attempts": 10, "mode": "adaptive"}))
    for item in read_manifest(args.manifest):
        is_image = item["modality"] == "image"
        vector = embed(runtime, args.model_id, "GENERIC_INDEX",
                       text=None if is_image else item["text"],
                       image_path=item["path"] if is_image else None)
        yield {
            "id": str(item["id"]),
            "vector": vector,
            "modality": item["modality"],
            "category": item.get("category", "uncategorized"),
            "source_uri": item.get("source_uri", ""),
            "content": item.get("text", ""),
        }


def write_s3vectors(session, args, records):
    client = session.client("s3vectors")
    batch, total = [], 0

    def flush():
        client.put_vectors(vectorBucketName=args.vector_bucket, indexName=args.index, vectors=batch)

    for record in records:
        batch.append({
            "key": record["id"],
            "data": {"float32": record["vector"]},
            "metadata": {key: record[key] for key in ("modality", "category", "source_uri", "content")
                         if record[key]},
        })
        if len(batch) == S3V_BATCH:
            flush()
            total += len(batch)
            batch = []
    if batch:
        flush()
        total += len(batch)
    return total


def write_pgvector(session, args, records):
    import psycopg

    statement = """
        INSERT INTO catalog_embeddings (id, modality, category, source_uri, content, embedding)
        VALUES (%s, %s, %s, %s, %s, %s::vector)
        ON CONFLICT (id) DO UPDATE SET
            modality = EXCLUDED.modality, category = EXCLUDED.category,
            source_uri = EXCLUDED.source_uri, content = EXCLUDED.content,
            embedding = EXCLUDED.embedding, updated_at = now()
    """
    total = 0
    with psycopg.connect(args.dsn) as connection:
        with connection.cursor() as cursor:
            for record in records:
                literal = "[" + ",".join(repr(float(v)) for v in record["vector"]) + "]"
                cursor.execute(statement, (record["id"], record["modality"], record["category"],
                                           record["source_uri"], record["content"], literal))
                total += 1
    return total


def write_opensearch(session, args, records):
    from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection

    auth = AWSV4SignerAuth(session.get_credentials(), session.region_name, "aoss")
    client = OpenSearch(
        hosts=[{"host": args.endpoint.replace("https://", "").rstrip("/"), "port": 443}],
        http_auth=auth, use_ssl=True, verify_certs=True,
        connection_class=RequestsHttpConnection, timeout=60,
    )
    total = 0
    for record in records:
        # Vector search collections do not accept custom _id values, so the business
        # id is a field. Re-running this ingest creates duplicates.
        client.index(index=args.index, body={
            "doc_id": record["id"], "embedding": record["vector"], "modality": record["modality"],
            "category": record["category"], "source_uri": record["source_uri"],
            "content": record["content"],
        })
        total += 1
    return total


def setup_s3v(session, args):
    client = session.client("s3vectors")
    try:
        client.create_vector_bucket(vectorBucketName=args.vector_bucket)
    except client.exceptions.ConflictException:
        print("Vector bucket already exists")
    client.create_index(
        vectorBucketName=args.vector_bucket, indexName=args.index, dataType="float32",
        dimension=DIMENSION, distanceMetric="cosine",
        metadataConfiguration={"nonFilterableMetadataKeys": ["content", "source_uri"]},
    )
    print("Index created")


def query_s3v(session, args):
    runtime = session.client("bedrock-runtime")
    vector = embed(runtime, args.model_id, "GENERIC_RETRIEVAL", text=args.text)
    request = {
        "vectorBucketName": args.vector_bucket, "indexName": args.index, "topK": args.top_k,
        "queryVector": {"float32": vector}, "returnMetadata": True, "returnDistance": True,
    }
    if args.category:
        request["filter"] = {"category": args.category}
    response = session.client("s3vectors").query_vectors(**request)
    for match in response["vectors"]:
        print(match["key"], match.get("distance"), match.get("metadata"))


def cleanup_s3v(session, args):
    client = session.client("s3vectors")
    client.delete_index(vectorBucketName=args.vector_bucket, indexName=args.index)
    print("Index deleted")
    if args.delete_bucket:
        client.delete_vector_bucket(vectorBucketName=args.vector_bucket)
        print("Vector bucket deleted")


def ingest(session, args):
    required = {"s3vectors": ["vector_bucket", "index"], "pgvector": ["dsn"],
                "opensearch": ["endpoint", "index"]}
    missing = [name for name in required[args.sink] if not getattr(args, name)]
    if missing:
        raise SystemExit(f"sink {args.sink} requires: {missing}")
    writer = {"s3vectors": write_s3vectors, "pgvector": write_pgvector,
              "opensearch": write_opensearch}[args.sink]
    print(f"Wrote {writer(session, args, embedded_records(session, args))} records")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region")
    commands = parser.add_subparsers(dest="command", required=True)

    load = commands.add_parser("ingest")
    load.add_argument("--sink", choices=["s3vectors", "pgvector", "opensearch"], required=True)
    load.add_argument("--manifest", required=True)
    load.add_argument("--model-id", required=True)
    load.add_argument("--vector-bucket")
    load.add_argument("--index")
    load.add_argument("--dsn", help="libpq connection string; pass the password via PGPASSWORD")
    load.add_argument("--endpoint", help="OpenSearch Serverless collection endpoint")
    load.set_defaults(handler=ingest)

    for name, handler in (("setup-s3v", setup_s3v), ("query-s3v", query_s3v), ("cleanup-s3v", cleanup_s3v)):
        command = commands.add_parser(name)
        command.add_argument("--vector-bucket", required=True)
        command.add_argument("--index", required=True)
        command.set_defaults(handler=handler)
        if name == "query-s3v":
            command.add_argument("--text", required=True)
            command.add_argument("--model-id", required=True)
            command.add_argument("--top-k", type=int, default=5)
            command.add_argument("--category")
        if name == "cleanup-s3v":
            command.add_argument("--delete-bucket", action="store_true")

    args = parser.parse_args()
    args.handler(boto3.Session(region_name=args.region), args)


if __name__ == "__main__":
    main()
