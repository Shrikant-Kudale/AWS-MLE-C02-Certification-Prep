"""Create or delete an OpenSearch Serverless vector collection and its k-NN index."""
import argparse
import json
import time

import boto3
from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection
from opensearchpy.exceptions import AuthorizationException, NotFoundError

DIMENSION = 1024


def ensure(action, conflict):
    try:
        action()
    except conflict:
        print("Already exists; keeping it")


def find_collection(aoss, name):
    details = aoss.batch_get_collection(names=[name])["collectionDetails"]
    return details[0] if details else None


def create(session, args):
    if not args.allow_public and not args.vpce_id:
        raise SystemExit("choose --vpce-id (recommended) or --allow-public")
    aoss = session.client("opensearchserverless")
    conflict = aoss.exceptions.ConflictException
    resource = f"collection/{args.name}"

    encryption = {"Rules": [{"ResourceType": "collection", "Resource": [resource]}], "AWSOwnedKey": True}
    ensure(lambda: aoss.create_security_policy(
        name=args.name, type="encryption", policy=json.dumps(encryption)), conflict)

    network = {"Rules": [{"ResourceType": "collection", "Resource": [resource]}]}
    if args.allow_public:
        network["AllowFromPublic"] = True
    else:
        network["AllowFromPublic"] = False
        network["SourceVPCEs"] = [args.vpce_id]
    ensure(lambda: aoss.create_security_policy(
        name=args.name, type="network", policy=json.dumps([network])), conflict)

    access = [{
        "Rules": [
            {"ResourceType": "index", "Resource": [f"index/{args.name}/*"],
             "Permission": ["aoss:CreateIndex", "aoss:DescribeIndex", "aoss:ReadDocument",
                            "aoss:WriteDocument", "aoss:DeleteIndex", "aoss:UpdateIndex"]},
            {"ResourceType": "collection", "Resource": [resource],
             "Permission": ["aoss:DescribeCollectionItems"]},
        ],
        "Principal": [args.principal_arn],
    }]
    ensure(lambda: aoss.create_access_policy(name=args.name, type="data", policy=json.dumps(access)), conflict)

    request = {"name": args.name, "type": "VECTORSEARCH"}
    if args.collection_group:
        request["collectionGroupName"] = args.collection_group
    if args.standby_replicas:
        request["standbyReplicas"] = args.standby_replicas
    ensure(lambda: aoss.create_collection(**request), conflict)

    deadline = time.time() + 1200
    while True:
        detail = find_collection(aoss, args.name)
        if detail and detail["status"] == "ACTIVE":
            break
        if (detail and detail["status"] == "FAILED") or time.time() > deadline:
            raise SystemExit(f"collection did not become active: {detail}")
        print("Waiting for collection")
        time.sleep(20)

    endpoint = detail["collectionEndpoint"]
    client = OpenSearch(
        hosts=[{"host": endpoint.replace("https://", ""), "port": 443}],
        http_auth=AWSV4SignerAuth(session.get_credentials(), session.region_name, "aoss"),
        use_ssl=True, verify_certs=True, connection_class=RequestsHttpConnection, timeout=60,
    )
    # Vectors are unit length, so L2 ranking matches cosine ranking.
    body = {
        "settings": {"index.knn": True},
        "mappings": {"properties": {
            "embedding": {"type": "knn_vector", "dimension": DIMENSION,
                          "method": {"name": "hnsw", "engine": "faiss", "space_type": "l2",
                                     "parameters": {"m": 16, "ef_construction": 128}}},
            "doc_id": {"type": "keyword"}, "modality": {"type": "keyword"},
            "category": {"type": "keyword"}, "source_uri": {"type": "keyword", "index": False},
            "content": {"type": "text"},
        }},
    }
    for attempt in range(10):  # data access policies take a short time to propagate
        try:
            try:
                client.indices.get(index=args.index)
                print("Index already exists")
            except NotFoundError:
                client.indices.create(index=args.index, body=body)
                print("Index created")
            break
        except AuthorizationException:
            if attempt == 9:
                raise
            time.sleep(15)
    print(f"Endpoint: {endpoint}")


def delete(session, args):
    aoss = session.client("opensearchserverless")
    detail = find_collection(aoss, args.name)
    if detail:
        aoss.delete_collection(id=detail["id"])
        deadline = time.time() + 1200
        while find_collection(aoss, args.name):
            if time.time() > deadline:
                raise SystemExit("timed out waiting for collection deletion")
            print("Waiting for deletion")
            time.sleep(20)
    missing = aoss.exceptions.ResourceNotFoundException
    for kind, call in (
        ("data", aoss.delete_access_policy),
        ("network", aoss.delete_security_policy),
        ("encryption", aoss.delete_security_policy),
    ):
        try:
            call(name=args.name, type=kind)
        except missing:
            print(f"No {kind} policy to delete")
    print("Cleanup complete")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region")
    commands = parser.add_subparsers(dest="command", required=True)

    make = commands.add_parser("create")
    make.add_argument("--name", required=True)
    make.add_argument("--index", default="products")
    make.add_argument("--principal-arn", required=True, help="IAM role or user ARN for data access")
    make.add_argument("--vpce-id")
    make.add_argument("--allow-public", action="store_true")
    make.add_argument("--collection-group", help="existing collection group, for example a NextGen group")
    make.add_argument("--standby-replicas", choices=["ENABLED", "DISABLED"])
    make.set_defaults(handler=create)

    remove = commands.add_parser("delete")
    remove.add_argument("--name", required=True)
    remove.set_defaults(handler=delete)

    args = parser.parse_args()
    args.handler(boto3.Session(region_name=args.region), args)


if __name__ == "__main__":
    main()
