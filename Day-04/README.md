# Day 04: Vector Stores and Multimodal Embedding Ingestion

**Curriculum date:** 2026-10-04 (schedule label)
**Domain:** 1, Data preparation for ML and AI
**Task:** 1.1 Collect and store data (vector databases; text, image and audio ingestion)

## Architecture guide

```mermaid
flowchart LR
  O[(S3: text and images)] --> M[Manifest JSONL]
  M --> E[Bedrock multimodal embedding model]
  E --> V1[(OpenSearch Serverless vector collection)]
  E --> V2[(Aurora PostgreSQL + pgvector HNSW)]
  E --> V3[(S3 Vectors index)]
  Q[Query text or image] --> E2[Same model and dimension] --> V1 & V2 & V3
```

An embedding maps content to a vector so that similar meaning sits close together. Rules that matter:

- Query and document vectors must come from the **same model, dimension and normalization**. Changing the model means re-embedding the corpus.
- The index distance metric must suit the vectors: cosine, inner product, or Euclidean (L2). For unit-length vectors they rank results identically (L2 ascending, inner product and cosine similarity descending).
- A multimodal model places text and images in a shared space, enabling text-to-image search.
- Audio can be embedded directly by models that support it, or transcribed with Amazon Transcribe and embedded as text.
- Store the source URI, chunk ID, tenant and access attributes as metadata for filtering and traceability.

## Approximate nearest neighbor indexes

| Index | Behavior | Tuning |
|---|---|---|
| Flat (exact) | Compares every vector; perfect recall, cost grows linearly | None |
| HNSW | Layered graph; high recall and low latency; memory heavy | `m`, `ef_construction` at build; `ef_search` at query |
| IVFFlat | Clusters vectors; smaller and faster to build | `lists` at build; `probes` at query; build after loading data |

Raising `ef_search` improves recall and increases latency.

## pgvector specifics

- Operators: `<->` L2, `<#>` negative inner product, `<=>` cosine distance. The operator class of the index (`vector_cosine_ops` and so on) must match the query operator, or the planner will not use the index.
- HNSW and IVFFlat on the `vector` type support up to 2,000 dimensions. For larger vectors use `halfvec` (up to 4,000) or request a smaller model dimension.
- Selective `WHERE` filters combined with ANN search can return fewer than `k` rows. Newer pgvector versions offer iterative index scans; partial indexes or partitioning also help.

## OpenSearch Serverless

A collection of type `VECTORSEARCH` needs an encryption policy, a network policy and a data access policy, plus IAM permission for `aoss:APIAccessAll`. Requests are SigV4 signed with service name `aoss`. AWS made a next-generation serverless option generally available in 2026 that uses collection groups and can scale compute to zero after idle time ([docs](https://docs.aws.amazon.com/opensearch-service/latest/developerguide/serverless-scale-to-zero.html)). The script can place a collection in an existing group. Index feature support can differ between generations, so check current documentation.

## S3 Vectors

S3 Vectors (generally available since December 2025) stores vectors in vector buckets and indexes with a query API. Documented limits include 1 to 4,096 dimensions and up to 500 vectors per `PutVectors` call ([limits](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-limitations.html)). Metadata can be filterable or declared non-filterable at index creation.

## Decision table

| Need | OpenSearch (Serverless or managed) | Aurora/RDS pgvector | S3 Vectors |
|---|---|---|---|
| Hybrid keyword plus vector search | Strong | Possible with PostgreSQL full-text | Limited compared with a search engine |
| SQL joins and transactions with business data | No | Strong | No |
| Lowest-cost large corpus, modest query rate | Higher compute cost | Instance cost grows with memory | Strong |
| High QPS, low latency | Strong | Good when the index fits in memory | Lower priority workloads |
| Operations | Managed | Database administration remains | Minimal |
| Bedrock Knowledge Bases store | Supported | Supported (Aurora) | Supported |

## Exam traps

- A dimension mismatch between model and index fails at write time.
- Do not put large raw text in filterable metadata.
- Data access policies in OpenSearch Serverless are separate from IAM policies; both are needed.
- Vector search finds similar items; it does not enforce authorization unless you filter on trusted attributes.
- Higher dimensions cost more storage and compute and do not guarantee better retrieval. Measure recall on your own queries.

## Enterprise use case

A retailer embeds product photos and descriptions into one space. Shoppers search with text or a photo. OpenSearch serves interactive search, while S3 Vectors holds a long tail of historical catalog items for occasional lookups.

## Lab

Files: `embed_ingest.py`, `aoss_vector.py`, `pgvector_schema.sql`. Vector dimension is 1,024 throughout.

The manifest is JSONL with `id`, `modality` (`text` or `image`), `text` or a local image `path`, `source_uri` and `category`. The request body follows the Amazon Nova multimodal embeddings schema, so pass a Nova multimodal embeddings model ID enabled in your Region. Other embedding models need a different request body. Audio is not handled by this script; transcribe it first.

1. S3 Vectors: `python embed_ingest.py setup-s3v --vector-bucket my-lab-vectors --index products`
2. Ingest: `python embed_ingest.py ingest --sink s3vectors --vector-bucket my-lab-vectors --index products --manifest items.jsonl --model-id <model id>`
3. Query: `python embed_ingest.py query-s3v --vector-bucket my-lab-vectors --index products --text "red running shoes" --model-id <model id>`
4. pgvector: `psql "$DB_URL" -f pgvector_schema.sql`, then ingest with `--sink pgvector --dsn "host=... dbname=... user=... sslmode=require"` and supply the password through `PGPASSWORD`.
5. OpenSearch: `python aoss_vector.py create --name mla-day04 --principal-arn <your role arn> --allow-public`, then ingest with `--sink opensearch --endpoint <endpoint> --index products`.
6. Cleanup: `python embed_ingest.py cleanup-s3v ...`, `python aoss_vector.py delete --name mla-day04`, and drop the table or delete the Aurora cluster.

**Cost warning:** model invocations, Aurora capacity and OpenSearch Serverless capacity are billable; classic serverless collections bill a minimum capacity while idle. Delete them immediately after the lab. `--allow-public` exposes a network endpoint (still IAM protected); use a VPC endpoint in production.

## Scenario questions

### Question 1
A team stores embeddings in Aurora PostgreSQL. Queries use `ORDER BY embedding <=> $1`, but run sequential scans despite an HNSW index created with `vector_l2_ops`. What is the fix?

- A. Increase the database storage
- B. Create the HNSW index with `vector_cosine_ops`
- C. Replace HNSW with a B-tree index
- D. Remove the LIMIT clause

<details><summary>Answer and rationale</summary>

**Answer: B**

- A is wrong: storage does not affect operator matching.
- B is correct: the operator class must match the cosine distance operator.
- C is wrong: B-tree cannot serve nearest neighbor search on vectors.
- D is wrong: index-based ANN search depends on ordering with a limit.
</details>

### Question 2
Millions of document vectors are queried a few times per hour. Sub-second latency is acceptable and minimal cost and operations are required. Which store is best?

- A. A large Aurora provisioned cluster
- B. A self-managed vector database on EC2
- C. A managed OpenSearch domain with many hot nodes
- D. Amazon S3 Vectors

<details><summary>Answer and rationale</summary>

**Answer: D**

- A is wrong: always-on instances are costly for light traffic.
- B is wrong: it maximizes operational work.
- C is wrong: hot capacity is oversized for the load.
- D is correct: it targets low-cost vector storage with infrequent queries.
</details>

### Question 3
After upgrading the embedding model, search relevance collapses although the new vectors have the same dimension. Why?

- A. Existing document vectors were produced by the old model and are not comparable
- B. The index needs more shards
- C. The S3 bucket is in another storage class
- D. Cosine distance cannot be used with new models

<details><summary>Answer and rationale</summary>

**Answer: A**

- A is correct: each model defines its own space; re-embed and reindex.
- B is wrong: shard count affects scale, not semantic compatibility.
- C is wrong: storage class does not change vector meaning.
- D is wrong: the metric is independent of model novelty.
</details>

### Question 4
Which TWO are required for a principal to index documents into an OpenSearch Serverless collection? (Select TWO.)

- A. An S3 lifecycle rule
- B. An OpenSearch Serverless data access policy granting index permissions
- C. A database user created with SQL
- D. An EC2 key pair
- E. IAM permission for `aoss:APIAccessAll` on the collection

<details><summary>Answer and rationale</summary>

**Answers: B, E**

- A is wrong: unrelated to collection access.
- B is correct: data access policies control index and document operations.
- C is wrong: there is no SQL user model for this.
- D is wrong: no instances are accessed.
- E is correct: IAM must allow data plane API access.
</details>

### Question 5
An HNSW search is fast but misses relevant results. Which change most directly raises recall at query time?

- A. Lower the vector dimension
- B. Reduce `m` and rebuild
- C. Increase `ef_search`
- D. Disable metadata storage

<details><summary>Answer and rationale</summary>

**Answer: C**

- A is wrong: it changes representation and requires re-embedding.
- B is wrong: a sparser graph generally lowers recall.
- C is correct: more candidates are explored, at some latency cost.
- D is wrong: metadata does not control graph exploration.
</details>
