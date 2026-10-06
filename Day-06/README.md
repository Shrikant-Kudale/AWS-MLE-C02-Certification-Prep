# Day 06: SageMaker Feature Store and Point-in-Time Correctness

**Curriculum date:** 2026-10-06 (schedule label)
**Domain:** 1, Data preparation for ML and AI
**Task:** 1.2 Perform data transformation, feature engineering, and pre-processing

## Architecture guide

```mermaid
flowchart LR
  S[Streaming or batch feature jobs] -->|PutRecord| FG[Feature group]
  FG --> ON[(Online store: latest record per ID)]
  FG --> OFF[(Offline store: append-only history in S3, Glue catalog)]
  ON -->|GetRecord / BatchGetRecord| INF[Real-time inference]
  OFF -->|Athena point-in-time query| TR[Training dataset]
```

A **feature group** is a table-like resource with typed feature definitions (`String`, `Integral`, `Fractional`). Two fields are mandatory:

- **RecordIdentifier**: the entity key, such as `customer_id`.
- **EventTime**: when the feature values became true. Either `Fractional` (Unix seconds) or `String` in ISO-8601 UTC form such as `2026-10-06T12:00:00Z`.

## Online versus offline

| Property | Online store | Offline store |
|---|---|---|
| Content | Record with the latest event time per identifier | Full history |
| Access | Low-latency key lookup | Athena, Spark, bulk reads |
| Purpose | Inference | Training, batch scoring, audit |
| Write visibility | Immediate | Asynchronous; typically within minutes |
| Options | Standard or InMemory storage, TTL | Glue or Iceberg table format |

When both are enabled, a single `PutRecord` feeds both, which reduces training-serving skew. A record with an older event time than the online record is kept offline but does not replace the online value.

Offline tables include `write_time`, `api_invocation_time` and `is_deleted` columns.

## Point-in-time joins

Training rows must use only feature values that were known at the label's timestamp. Joining labels to the latest feature values leaks the future.

1. Join on entity ID where `event_time <= label_time` (optionally within a maximum age).
2. Rank candidates by `event_time`, then `api_invocation_time`, then `write_time`, all descending.
3. Keep the top row per label, then drop it if it is a deletion marker. Filtering deletions before ranking would revive older values.
4. For strict reproduction of what serving could see, also require `api_invocation_time <= label_time`, which excludes late-arriving or backfilled values. Do not apply this to a historical backfill, or nothing will match.

## Decision table

| Need | Feature Store | Plain S3 plus Glue | DynamoDB | ElastiCache |
|---|---|---|---|---|
| Reuse and discovery of ML features | Built in | Manual | Manual | No |
| History for point-in-time training | Offline store | You design it | You design it | No |
| Low-latency serving | Online store | No | Yes | Yes |
| Training-serving consistency | One ingestion path | Two paths likely | Two paths likely | Two paths likely |
| Simple one-off batch model | Possibly unnecessary | Often enough | No | No |

Ingestion options include `PutRecord`, the SageMaker Python SDK `FeatureGroup.ingest`, the Feature Store Spark connector for large batches, and stream consumers such as Lambda. Cross-account sharing is available through AWS RAM.

## Exam traps

- EventTime is not the ingestion time unless you set it that way.
- The online store is not a history database.
- Offline data is not immediately queryable.
- A soft delete marks a record deleted; a hard delete removes the online record. Offline history needs separate handling for erasure requirements (Iceberg tables simplify removal).
- Deleting a feature group does not delete offline S3 data or the Glue table.
- Many frequent small writes to an offline-only Glue table create small files; Iceberg compaction helps.
- Choose InMemory storage for the lowest latency and collection types; it has different cost and capacity behavior.

## Enterprise use case

A lender shares `customer_credit_features` across underwriting and collections models. Streaming updates serve real-time decisions, while auditors reconstruct exactly which values were available when each past decision was made.

## Lab

Files: `feature_store.py` (boto3 lifecycle and Athena join), `pit_join_local.py` (pandas illustration of the same logic).

1. `python feature_store.py create --name mla-day06-customers --role-arn <role> --offline-s3 s3://bucket/featurestore --region us-east-1`. The role must trust SageMaker and allow S3 and Glue access.
2. `python feature_store.py ingest --name mla-day06-customers --csv features.csv --region us-east-1`. Columns: `customer_id,event_time,txn_count_30d,avg_amount_30d`, where `event_time` is Unix seconds.
3. `python feature_store.py get --name mla-day06-customers --id c000001 --region us-east-1`
4. After offline data appears, create an Athena table of labels with `customer_id` (string), `label_time` (double) and `label` (int).
5. `python feature_store.py pit-query --name mla-day06-customers --labels-database mydb --labels-table labels --output-s3 s3://bucket/athena/ --region us-east-1`
6. Compare locally: `python pit_join_local.py --features features.csv --labels labels.csv --output training.csv`
7. Cleanup: `python feature_store.py delete --name mla-day06-customers --region us-east-1`, then remove the Glue table and the offline S3 prefix it reports.

**Cost warning:** online reads, writes and storage, S3, Athena scans and KMS are billable. Delete the group after the lab.

## Scenario questions

### Question 1
A churn model uses each customer's most recent features joined to labels from six months ago. Offline accuracy is excellent and production accuracy is poor. What is the fix?

- A. Use a larger training instance
- B. Perform a point-in-time join using EventTime no later than each label time
- C. Read training data from the online store
- D. Remove the record identifier

<details><summary>Answer and rationale</summary>

**Answer: B**

- A is wrong: the problem is leakage.
- B is correct: training then sees only past information.
- C is wrong: the online store holds latest values, which worsens leakage.
- D is wrong: joins require the identifier.
</details>

### Question 2
A real-time fraud service needs the newest features for one card with single-digit to low millisecond latency. Which path is right?

- A. Query the offline store with Athena per request
- B. Run a Glue crawler per request
- C. Call GetRecord against the online store
- D. Download the offline Parquet files at startup only

<details><summary>Answer and rationale</summary>

**Answer: C**

- A is wrong: Athena is too slow for per-request serving.
- B is wrong: crawlers catalog data.
- C is correct: this is the online store's purpose.
- D is wrong: values would be stale.
</details>

### Question 3
A delayed pipeline writes a record whose EventTime is older than the current online record. What happens?

- A. The online store keeps the newer record, and the offline store retains the older one as history
- B. The online store is overwritten with the older record
- C. The write deletes all records for that ID
- D. The feature group is disabled

<details><summary>Answer and rationale</summary>

**Answer: A**

- A is correct: online keeps the latest event time; offline appends history.
- B is wrong: older event times do not replace newer ones.
- C is wrong: a put is not a delete.
- D is wrong: late data is normal.
</details>

### Question 4
Which TWO attributes must every feature group define? (Select TWO.)

- A. A KMS customer managed key
- B. Record identifier feature name
- C. An InMemory storage type
- D. Event time feature name
- E. An Athena workgroup

<details><summary>Answer and rationale</summary>

**Answers: B, D**

- A is wrong: customer managed keys are optional.
- B is correct: it identifies the entity.
- C is wrong: Standard storage is available and is the default.
- D is correct: it orders record versions in time.
- E is wrong: Athena is only a query tool.
</details>

### Question 5
Data scientists report that records ingested one minute ago appear online but not in the offline store. What is the most likely explanation?

- A. The record identifier is invalid
- B. The online store discards offline data
- C. IAM blocks online reads
- D. Offline writes are buffered and asynchronous

<details><summary>Answer and rationale</summary>

**Answer: D**

- A is wrong: the online write succeeded.
- B is wrong: both stores receive the record when enabled.
- C is wrong: online reads work.
- D is correct: allow several minutes before querying.
</details>
