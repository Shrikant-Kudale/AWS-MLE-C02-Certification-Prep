# Day 03: Streaming Ingestion and the Data Catalog

**Curriculum date:** 2026-10-03 (schedule label)
**Domain:** 1, Data preparation for ML and AI
**Task:** 1.1 Collect and store data

## Architecture guide

```
 producers                 buffer/transport              delivery and storage
 +---------+  PutRecords  +----------------------+      +--------------------+
 | apps,   |------------->| Kinesis Data Streams |----->| Amazon Data        |
 | devices |              +----------+-----------+      | Firehose           |
 +---------+                         |                  | JSON -> Parquet    |
      |                              v                  +---------+----------+
      |                   Lambda / Managed Flink                  v
      |  Kafka protocol   +----------------------+       +--------------------+
      +------------------>| Amazon MSK           |------>| S3 data lake       |
                          +----------------------+ MSK   +---------+----------+
                                                   Connect         v
                                                        Glue crawler -> Data Catalog
                                                        -> Athena, Glue ETL, EMR
```

## Core concepts

**Kinesis Data Streams** keeps ordered records per shard. In provisioned mode each shard accepts 1 MB/s or 1,000 records/s of writes and serves 2 MB/s of shared reads; enhanced fan-out gives each registered consumer its own 2 MB/s per shard. On-demand mode manages capacity for you. Retention is 24 hours by default and extendable up to 365 days, which allows replay. The partition key decides the shard, so a skewed key creates a hot shard. `PutRecords` takes up to 500 records and can partially fail: check `FailedRecordCount` and retry only failed entries. The classic record limit is 1 MiB; AWS has added opt-in larger records, so check the current quota.

**Amazon Data Firehose** (formerly Kinesis Data Firehose) is managed delivery to destinations such as S3, Redshift, OpenSearch and Apache Iceberg tables. It buffers by size or time, so it is near real time rather than instantaneous. It can invoke Lambda to transform records and convert JSON to Parquet or ORC using a schema from a Glue table. Format conversion requires a buffer size of at least 64 MB, and CSV input must first be turned into JSON.

**Amazon MSK** is managed Apache Kafka (provisioned or serverless). Choose it when you need the Kafka API, existing connectors, log compaction or consumer-group semantics. Authentication options include IAM, SASL/SCRAM and mutual TLS.

**AWS Glue** crawlers infer schema and partitions and write table definitions to the Data Catalog. Crawlers do not copy or transform data. Classifiers, exclude patterns, schema change policies and recrawl policies control behavior. For predictable layouts, **partition projection** in Athena or explicit table definitions avoid repeated crawls.

## Decision table

| Requirement | Kinesis Data Streams | Data Firehose | MSK | Glue (batch) |
|---|---|---|---|---|
| Replay by multiple consumers | Yes | No | Yes | Not a stream buffer |
| Custom real-time consumers | Yes | No, delivery only | Yes | Streaming ETL jobs can consume |
| Load to S3 with no consumer code | Needs a consumer | Yes | Needs MSK Connect or a Firehose source | Scheduled jobs |
| Kafka compatibility | No | No | Yes | No |
| Operational effort | Low to medium | Lowest | Higher (lower with Serverless) | Low |
| Typical latency | Sub-second to seconds | Seconds to minutes (buffered) | Sub-second | Minutes or more |

Other ingestion tools: AWS DMS for database change capture, DataSync for file transfer, AppFlow for SaaS sources, Managed Service for Apache Flink for stateful windowed processing.

## Multimodal data

C02 adds ingesting text, images and audio. Store binary objects in S3 and put a small event (S3 URI, content type, checksum, labels) on the stream. Do not push large media through streams. Amazon Transcribe and Textract convert audio and documents into text for later processing.

## Exam traps

- Firehose is not a replayable stream.
- Adding consumers to a shared-throughput stream increases contention; enhanced fan-out solves it.
- Ordering is guaranteed only within a shard (Kinesis) or partition (Kafka).
- A crawler set to `CRAWL_NEW_FOLDERS_ONLY` requires `LOG` for both schema change behaviors, so it will not update existing table schemas.
- Many small files slow queries; increase buffering or compact.
- Delivery is at least once in common paths, so design consumers to tolerate duplicates.

## Enterprise use case

A payments company streams transaction events into Kinesis. A Flink application computes short-window features for fraud scoring, while Firehose writes the same stream to Parquet for training. Both consumers read independently, and replay supports backfilling a corrected feature.

## Lab

Files: `ingestion_stack.yaml` (stream, Firehose, Glue database, table, crawler and roles), `kinesis_ingest.py` (producer and crawler runner), `msk_producer.py`.

1. `aws cloudformation deploy --template-file ingestion_stack.yaml --stack-name mla-day03 --capabilities CAPABILITY_IAM --parameter-overrides DataBucketName=my-lab-bucket`
2. Read the stack outputs for the stream and crawler names.
3. `python kinesis_ingest.py produce --stream <StreamName> --count 2000`
4. Wait for the buffer interval, then `python kinesis_ingest.py crawl --crawler <CrawlerName>`.
5. Query the table in Athena.
6. Optional MSK step: with an existing IAM-authenticated cluster, network access and an existing topic, run `python msk_producer.py --bootstrap <brokers:9098> --topic events --region us-east-1`. This needs the extra package `aws-msk-iam-sasl-signer-python`. The stack does not create an MSK cluster.
7. Cleanup: empty the `streaming/` and `streaming-errors/` prefixes, then `aws cloudformation delete-stack --stack-name mla-day03`.

**Cost warning:** the stream bills while it exists, even when idle; Firehose, crawler runs, S3 and Athena are usage based. An MSK cluster bills continuously. Delete resources the same day. If your bucket uses SSE-KMS, grant the roles access to the key.

## Scenario questions

### Question 1
Clickstream JSON must land in S3 as Parquet with minimal code and no servers. Delivery within a few minutes is acceptable. What should be used?

- A. An MSK cluster with a custom consumer on EC2
- B. Amazon Data Firehose with record format conversion using a Glue table
- C. A Glue crawler pointed at the web servers
- D. S3 Transfer Acceleration

<details><summary>Answer and rationale</summary>

**Answer: B**

- A is wrong: it requires cluster and consumer management.
- B is correct: Firehose buffers, converts and delivers without custom servers.
- C is wrong: crawlers catalog data; they do not ingest or convert it.
- D is wrong: it accelerates uploads and does no streaming or conversion.
</details>

### Question 2
A provisioned stream throttles writes although total throughput is well below the sum of shard limits. Records use the country code as partition key, and most traffic is from one country. What fixes it?

- A. Enable enhanced fan-out
- B. Increase retention to 7 days
- C. Attach Firehose to the stream
- D. Use a higher-cardinality partition key such as session ID

<details><summary>Answer and rationale</summary>

**Answer: D**

- A is wrong: enhanced fan-out affects reads.
- B is wrong: retention does not change write capacity.
- C is wrong: adding a consumer does not spread writes.
- D is correct: it distributes records across shards while keeping order per session.
</details>

### Question 3
A company runs Kafka applications and connectors on premises and wants to migrate with minimal code changes. Which service fits?

- A. Amazon MSK
- B. Kinesis Data Streams
- C. Amazon SQS FIFO queues
- D. AWS Glue crawlers

<details><summary>Answer and rationale</summary>

**Answer: A**

- A is correct: it provides the Apache Kafka API.
- B is wrong: producers and consumers would need rewriting.
- C is wrong: SQS has a different API and no replayable log.
- D is wrong: crawlers are not a messaging platform.
</details>

### Question 4
Five applications read the same Kinesis stream and are falling behind because of read throttling. Which change gives each consumer dedicated throughput?

- A. Lower the producer batch size
- B. Create one partition key per consumer
- C. Register the consumers for enhanced fan-out
- D. Turn on S3 versioning

<details><summary>Answer and rationale</summary>

**Answer: C**

- A is wrong: producer batching does not raise read limits.
- B is wrong: partition keys route writes, not consumers.
- C is correct: each registered consumer gets dedicated read throughput per shard.
- D is wrong: unrelated to stream reads.
</details>

### Question 5
Which TWO statements about a Glue crawler are correct? (Select TWO.)

- A. It converts CSV files to Parquet
- B. It can add new partitions to a Data Catalog table
- C. It stores a copy of the source data in the catalog
- D. It guarantees schema never changes
- E. Its schema change policy controls how detected changes are applied

<details><summary>Answer and rationale</summary>

**Answers: B, E**

- A is wrong: conversion needs ETL or Firehose.
- B is correct: partition discovery is a main function.
- C is wrong: the catalog holds metadata only.
- D is wrong: it detects change; it does not prevent it.
- E is correct: update, log or deprecate behaviors are configurable.
</details>
