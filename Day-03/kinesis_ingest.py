"""Produce sample events to Kinesis Data Streams and run a Glue crawler."""
import argparse
import datetime as dt
import json
import random
import time
import uuid

import boto3

BATCH_LIMIT = 500


def make_event(customers):
    return {
        "event_id": str(uuid.uuid4()),
        "customer_id": f"c{random.randrange(customers):06d}",
        "event_type": random.choice(["view", "cart", "purchase"]),
        "amount": round(random.uniform(1, 500), 2),
        "event_time": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


def put_with_retry(client, stream, records, max_attempts):
    """PutRecords can partially fail; resend only the failed entries with backoff."""
    pending = records
    for attempt in range(max_attempts):
        response = client.put_records(StreamName=stream, Records=pending)
        if response["FailedRecordCount"] == 0:
            return
        pending = [record for record, outcome in zip(pending, response["Records"]) if "ErrorCode" in outcome]
        time.sleep(min(2 ** attempt * 0.1, 5) + random.random() * 0.1)
    raise RuntimeError(f"{len(pending)} records still failing after {max_attempts} attempts")


def produce(session, args):
    client = session.client("kinesis")
    sent = 0
    while sent < args.count:
        events = [make_event(args.customers) for _ in range(min(BATCH_LIMIT, args.count - sent))]
        records = [
            {"Data": (json.dumps(event) + "\n").encode("utf-8"), "PartitionKey": event["customer_id"]}
            for event in events
        ]
        put_with_retry(client, args.stream, records, args.max_attempts)
        sent += len(records)
        print(f"Sent {sent}/{args.count}")


def crawl(session, args):
    glue = session.client("glue")
    try:
        glue.start_crawler(Name=args.crawler)
    except glue.exceptions.CrawlerRunningException:
        print("Crawler already running; waiting for it")
    deadline = time.time() + args.timeout_seconds
    while time.time() < deadline:
        time.sleep(15)
        crawler = glue.get_crawler(Name=args.crawler)["Crawler"]
        if crawler["State"] == "READY":
            last = crawler.get("LastCrawl", {})
            print(f"Last crawl: {last.get('Status')} {last.get('ErrorMessage', '')}")
            if last.get("Status") != "SUCCEEDED":
                raise SystemExit(1)
            paginator = glue.get_paginator("get_tables")
            for page in paginator.paginate(DatabaseName=crawler["DatabaseName"]):
                for table in page["TableList"]:
                    columns = [c["Name"] for c in table.get("StorageDescriptor", {}).get("Columns", [])]
                    keys = [k["Name"] for k in table.get("PartitionKeys", [])]
                    print(f"{table['Name']}: columns={columns} partitions={keys}")
            return
        print(f"Crawler state: {crawler['State']}")
    raise SystemExit("timed out waiting for crawler")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region")
    commands = parser.add_subparsers(dest="command", required=True)

    producer = commands.add_parser("produce")
    producer.add_argument("--stream", required=True)
    producer.add_argument("--count", type=int, default=1000)
    producer.add_argument("--customers", type=int, default=5000)
    producer.add_argument("--max-attempts", type=int, default=8)
    producer.set_defaults(handler=produce)

    crawler = commands.add_parser("crawl")
    crawler.add_argument("--crawler", required=True)
    crawler.add_argument("--timeout-seconds", type=int, default=900)
    crawler.set_defaults(handler=crawl)

    args = parser.parse_args()
    args.handler(boto3.Session(region_name=args.region), args)


if __name__ == "__main__":
    main()
