# Day 02: Storage Services and ML Data Formats

**Curriculum date:** 2026-10-02 (schedule label)
**Domain:** 1, Data preparation for ML and AI
**Task:** 1.1 Collect and store data

## Architecture guide

```mermaid
flowchart LR
  S[Source files] -->|multipart upload| R[(S3 raw zone)]
  R -->|partitioner or Glue ETL| C[(S3 curated zone: Parquet, partitioned)]
  C --> A[Athena / Glue / EMR]
  C --> T[SageMaker training: File, FastFile or Pipe mode]
  R -->|lifecycle rules| G[(Glacier classes)]
```

S3 is the usual system of record: durable, decoupled from compute, and integrated with Glue, Athena and SageMaker AI. Keep an immutable raw prefix and a curated prefix, enable versioning where reproducibility matters, and encrypt with SSE-S3 or SSE-KMS.

## S3 storage classes

| Class | Access pattern | Notes |
|---|---|---|
| Standard | Frequent | Default for active training data |
| Intelligent-Tiering | Unknown or changing | Moves objects between tiers automatically; monitoring fee applies |
| Standard-IA | Infrequent, millisecond access | 30-day minimum duration, retrieval fee |
| One Zone-IA | Infrequent, re-creatable | Single Availability Zone |
| Express One Zone | Very frequent, latency sensitive | Directory buckets, single AZ; co-locate compute |
| Glacier Instant Retrieval | Rare, millisecond access | 90-day minimum |
| Glacier Flexible Retrieval | Archive, minutes to hours | Restore required; 90-day minimum |
| Glacier Deep Archive | Coldest, hours | Restore required; 180-day minimum |

## Decision table: S3, EBS, EFS, FSx for Lustre

| Dimension | S3 | EBS | EFS | FSx for Lustre |
|---|---|---|---|---|
| Type | Object | Block | NFS file | Parallel file system |
| Sharing | Any number of clients via API | Normally one instance (io1/io2 Multi-Attach within an AZ) | Many clients, multi-AZ option | Many clients |
| Strength | Scale, cost, durability | Low-latency volume for one host | Shared POSIX files, elastic | Very high throughput, S3 data repository link |
| ML fit | Data lake, model artifacts | Instance scratch and notebooks | Shared notebooks and code | Large distributed training reading many files |

Configuring EFS or FSx for Lustre as a training data loading source is **de-emphasized in C02** (removed from the skill list). Still recognize the trade-off: SageMaker training accepts S3, EFS and FSx for Lustre input channels, and file systems require the job to run in a VPC that can reach them.

## S3 input modes for training

| Mode | Behavior | Choose when |
|---|---|---|
| File | Downloads data before training starts | Small to medium datasets, random access |
| FastFile | Streams from S3 through a file interface, on demand | Large datasets, mostly sequential reads, fast start |
| Pipe | Streams through a FIFO pipe | Streaming-capable algorithms, often with RecordIO-protobuf |

## Data formats

| Format | Layout | Best for | Watch out |
|---|---|---|---|
| CSV | Row text | Interchange, built-in tabular algorithms | No types; SageMaker built-ins expect no header and target in the first column for training CSV |
| JSON Lines | One JSON object per line | FM fine-tuning and batch inference, semi-structured events | Larger and slower for analytics |
| Parquet | Columnar | Athena, Spark, selective column reads | Poor for single-row appends |
| ORC | Columnar | Hive-centric lakes | Fewer ML tools read it natively than Parquet |
| Avro | Row, embedded schema | Streaming with schema evolution | Not columnar |
| RecordIO-protobuf | Binary records | Built-in algorithms with Pipe mode | Needs conversion; not human readable |
| TFRecord / WebDataset | Binary or tar shards | Deep learning input pipelines | Framework specific |

**Partitioning:** Hive-style prefixes such as `year=2026/month=10/` let engines skip data. Partition on low-cardinality columns you filter by. Partitioning on a user ID creates millions of tiny files. Aim for files of roughly 128 MB or larger for analytics.

## Multipart upload essentials

- Recommended from about 100 MB; a single `PutObject` is limited to 5 GB.
- Parts are 5 MiB to 5 GiB (the last may be smaller), at most 10,000 parts. AWS raised the maximum object size to 50 TB in late 2025; confirm current limits in the S3 documentation.
- Parts can upload in parallel and be retried individually.
- Uncompleted uploads keep accruing storage charges. Abort them in code and add the `AbortIncompleteMultipartUpload` lifecycle rule.
- High-level `upload_file` does multipart automatically. The script here uses the low-level calls so you can see each step.
- Transfer Acceleration helps distant clients; AWS DataSync or Snow-family offerings (check current availability) address bulk migration.

## Exam traps

- One Zone-IA is wrong for irreplaceable data.
- Lifecycle transitions to IA classes have size and age considerations; many tiny objects can cost more after transition.
- Athena cost follows bytes scanned: columnar format, compression and partition pruning all reduce it.
- Gzip-compressed CSV is not splittable; Snappy inside Parquet remains splittable at row-group level.
- SSE-KMS requires KMS permissions for readers and writers, including `kms:GenerateDataKey` and `kms:Decrypt` for multipart uploads. S3 Bucket Keys reduce KMS request volume.

## Enterprise use case

A manufacturer uploads nightly 40 GB sensor extracts from plants. Multipart upload survives unreliable links; a partitioner converts the extracts to Parquet by date and plant; Athena queries scan a fraction of the data; lifecycle rules archive raw files after 90 days.

## Lab

Files: `multipart_upload.py`, `parquet_partitioner.py`, `s3_lifecycle.json`.

1. `python multipart_upload.py upload --file data.csv --bucket my-lab-bucket --key raw/data.csv`
2. `python parquet_partitioner.py --input data.csv --output s3://my-lab-bucket/curated/events --timestamp-column event_time --partition-columns region`
3. Apply lifecycle rules: `aws s3api put-bucket-lifecycle-configuration --bucket my-lab-bucket --lifecycle-configuration file://s3_lifecycle.json`. This **replaces** the bucket's existing lifecycle configuration, so use a lab bucket.
4. List leftovers: `python multipart_upload.py abort-stale --bucket my-lab-bucket --prefix raw/`
5. Cleanup: `python multipart_upload.py cleanup --bucket my-lab-bucket --prefix raw/ --yes`, then repeat for `curated/`.

**Cost warning:** storage, requests, KMS calls and early deletion from IA or Glacier classes are billable. In a versioned bucket, the cleanup adds delete markers; remove old versions separately.

## Scenario questions

### Question 1
Analysts query 5 of 200 columns from several terabytes of CSV in Athena and want lower cost. What is the best change?

- A. Move the CSV files to S3 Standard-IA
- B. Gzip each CSV into one large file
- C. Convert to compressed Parquet partitioned by commonly filtered columns
- D. Copy the data to EBS volumes

<details><summary>Answer and rationale</summary>

**Answer: C**

- A is wrong: it does not reduce bytes scanned and adds retrieval fees.
- B is wrong: all columns are still read, and large gzip files cannot be split.
- C is correct: column pruning and partition pruning reduce scanned bytes.
- D is wrong: Athena queries data through S3 and other connectors, not your EBS volumes.
</details>

### Question 2
A 30 GB upload over an unreliable network keeps restarting from zero. What should the engineer do?

- A. Use multipart upload and retry only failed parts
- B. Use a single PutObject with a longer timeout
- C. Enable S3 Object Lock
- D. Switch the bucket to One Zone-IA

<details><summary>Answer and rationale</summary>

**Answer: A**

- A is correct: parts are independent and individually retryable.
- B is wrong: a single PUT cannot exceed 5 GB.
- C is wrong: Object Lock protects against deletion and overwrite.
- D is wrong: storage class does not affect network resilience.
</details>

### Question 3
A training job reads 2 TB of image shards sequentially from S3. Startup takes too long because data is downloaded first. Which change needs the least effort?

- A. Move the data to Glacier Flexible Retrieval
- B. Use FastFile input mode
- C. Attach a larger EBS volume and keep File mode
- D. Convert the images to CSV

<details><summary>Answer and rationale</summary>

**Answer: B**

- A is wrong: archived objects need restoration before reading.
- B is correct: FastFile streams on demand with normal file paths.
- C is wrong: the full download still happens.
- D is wrong: CSV is unsuitable for images and does not change the download behavior.
</details>

### Question 4
Which TWO actions reduce hidden storage cost from failed large uploads? (Select TWO.)

- A. Enable Transfer Acceleration
- B. Enable bucket versioning
- C. Add an AbortIncompleteMultipartUpload lifecycle rule
- D. Increase the part size to 5 GiB for every file
- E. Call AbortMultipartUpload in the error handling path

<details><summary>Answer and rationale</summary>

**Answers: C, E**

- A is wrong: it speeds transfer and adds its own charge.
- B is wrong: versioning increases retained data and does not remove parts.
- C is correct: S3 removes stale parts automatically.
- D is wrong: part size does not clean up failures.
- E is correct: parts are released as soon as the failure is handled.
</details>

### Question 5
Intermediate features can be recreated at any time, are read a few times a month, and need millisecond access. Which class is most cost-effective?

- A. S3 Glacier Deep Archive
- B. S3 Standard
- C. S3 Express One Zone
- D. S3 One Zone-IA

<details><summary>Answer and rationale</summary>

**Answer: D**

- A is wrong: retrieval takes hours.
- B is wrong: it costs more to store infrequently read data.
- C is wrong: it targets very frequent, latency-sensitive access.
- D is correct: infrequent, millisecond access, and loss of one AZ is tolerable because data is re-creatable.
</details>
