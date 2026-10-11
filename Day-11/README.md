# Day 11 - Amazon Bedrock Knowledge Bases, RAG and Prompt Management

**Curriculum date:** 2026-10-11 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.1:** Choose a modeling approach

## Objectives

- Choose fixed-size, semantic, hierarchical or no chunking.
- Apply hybrid search, metadata filtering and reranking.
- Use `Retrieve` and `RetrieveAndGenerate`, and version prompts with Prompt Management.

## Architecture guide

```mermaid
flowchart LR
    subgraph Ingestion
      S3[(S3 docs + .metadata.json)] --> P[Parse] --> CH[Chunk] --> E[Embedding model] --> V[(Vector store)]
    end
    subgraph Query
      Q[Question] --> O[Query rewrite / decomposition] --> R[Retrieve: semantic or hybrid + filter]
      V --> R --> RR[Reranker] --> G[Generation model + prompt template + guardrail] --> A[Answer with citations]
    end
```

## Customer-managed versus managed knowledge bases

AWS made **Amazon Bedrock Managed Knowledge Base** generally available in June 2026. Bedrock runs the data store, supplies default embedding and reranking models, adds more native connectors and supports agentic retrieval; its documented chunking choices are default or fixed-size. **Customer-managed** knowledge bases let you pick the vector store and advanced chunking. The lab and most exam-style design questions below use the customer-managed type.

## Chunking decision table

| Strategy | How it splits | Use when | Cost or risk |
|---|---|---|---|
| Default | Service-chosen size at sentence boundaries | Quick start | Little control |
| `FIXED_SIZE` | `maxTokens` with `overlapPercentage` | Uniform prose, predictable cost | Can cut ideas apart |
| `SEMANTIC` | Breaks where embedding similarity drops (`maxTokens`, `bufferSize`, `breakpointPercentileThreshold`) | Topic shifts matter | Extra model processing at ingestion |
| `HIERARCHICAL` | Parent and child levels (`levelConfigurations`, `overlapTokens`); matches children, returns parents | Manuals and contracts needing precision plus context | Fewer results than requested after parent replacement; watch metadata size limits in some stores |
| `NONE` | One chunk per file | You pre-chunk upstream | Large files dilute embeddings |

Chunking is fixed when a data source is created. To change it, create a new data source and re-ingest.

Parsing precedes chunking. For tables, charts and scanned pages choose a foundation model parser or Bedrock Data Automation. A transformation Lambda can implement custom chunking.

## Retrieval controls

| Control | API field | Solves |
|---|---|---|
| Result count | `numberOfResults` | Recall versus context cost |
| Hybrid search | `overrideSearchType: HYBRID` | Exact terms such as part numbers or error codes |
| Metadata filter | `filter` (`equals`, `in`, `greaterThan`, `listContains`, `andAll`, `orAll`) | Tenant, region, date or document-class scoping |
| Implicit filter | `implicitFilterConfiguration` | Model derives filters from the question; model support is limited |
| Reranking | `rerankingConfiguration` | Right passage retrieved but ranked low |
| Query decomposition | `orchestrationConfiguration.queryTransformationConfiguration` | Multi-part questions |

Hybrid search requires a compatible store with a filterable text field (the user guide lists Amazon RDS, OpenSearch Serverless and MongoDB; verify the current list). For S3 sources, metadata lives beside each object as `file.pdf.metadata.json` under a `metadataAttributes` key; re-sync after changes. `stringContains` is not supported on every store.

## Vector store selection

| Store | Fits |
|---|---|
| OpenSearch Serverless | Full-featured search, hybrid, managed scaling; has a capacity cost floor |
| Aurora PostgreSQL (pgvector) | Teams that want SQL and relational joins |
| Amazon S3 Vectors | Large, cost-sensitive, less frequent queries |
| Neptune Analytics | GraphRAG relationships |
| Third-party stores | Existing investment |

The embedding model and vector index dimension must match; changing embedding models means re-embedding everything.

## API choice

| API | You get | Choose when |
|---|---|---|
| `Retrieve` | Ranked chunks, scores, locations, metadata | You own prompting, agent logic or post-processing |
| `RetrieveAndGenerate` | Grounded answer, citations, `sessionId` | Fastest managed Q&A |
| `Rerank` | Reordered documents | Reranking results from any source |

## Prompt Management

`CreatePrompt` stores a template with `{{variables}}`, model and inference settings. `CreatePromptVersion` takes an immutable snapshot. Invoke with Converse by passing the prompt version ARN as `modelId` plus `promptVariables`; you cannot also send `system`, `inferenceConfig`, `toolConfig` or `additionalModelRequestFields`. Promote versions through environments and roll back by changing the ARN. Knowledge base generation uses its own `textPromptTemplate` containing `$search_results$`.

## Exam traps

1. RAG supplies current facts; fine-tuning changes behavior or style. Frequently changing data points to RAG.
2. Updating S3 does not update the index until an ingestion job syncs it.
3. Metadata filters scope results, but the application must derive tenant filters from authenticated identity, never from user text.
4. Reranking cannot recover a chunk that was never retrieved. Retrieve more candidates, then rerank down.
5. Poor retrieval is not fixed by a bigger generator. Diagnose with retrieve-only tests first.

## Enterprise use case

A manufacturer serves technicians across 14 plants. Manuals use hierarchical chunking, error codes rely on hybrid search, a server-set `plant_id` filter isolates sites, a reranker promotes the exact procedure, and a versioned prompt demands citations. Guardrails contextual grounding checks block unsupported answers.

## Lab

Files: `kb_pipeline.py`, `prompt_registry.py`. Prerequisite: an existing customer-managed knowledge base with a vector store and service role, plus an S3 bucket.

```bash
python kb_pipeline.py create-source --region <r> --kb-id <id> --bucket-arn <arn> --prefix manuals/ --strategy hierarchical
python kb_pipeline.py ingest --region <r> --kb-id <id> --data-source-id <ds>
python kb_pipeline.py ask --region <r> --kb-id <id> --model-arn <arn> --reranker-arn <arn> \
  --search-type HYBRID --filter-key plant_id --filter-value P07 --question "How do I clear fault E42?"
python prompt_registry.py create --region <r> --name tech-support --model-id <id>
```

## Cost and cleanup

Embeddings, parsing, reranking and generation bill per use; the vector store bills while it exists, even when idle. Run `kb_pipeline.py delete-source` and `prompt_registry.py delete`. The source is created with deletion policy `DELETE`, so its vectors are removed. Delete the knowledge base and vector store separately if you made them for this lab.

## Scenario questions

### Q1
Users search for exact part numbers such as `QX-7741-B`, but semantic retrieval returns loosely related pages. What should the engineer try first?

- A. Raise generation temperature
- B. Enable hybrid search on a supported vector store
- C. Fine-tune the generation model on the catalog
- D. Use `NONE` chunking for the whole catalog file

<details><summary>Answer</summary>

**Correct: B.** Keyword matching complements vector similarity for identifiers.
- A is wrong: generation randomness does not affect retrieval.
- C is wrong: it is costly, goes stale and does not fix lookup.
- D is wrong: one huge chunk dilutes the embedding.
</details>

### Q2
Answers from long contracts match the right sentence but miss surrounding conditions. Which chunking strategy addresses this?

- A. Fixed-size with very small chunks and no overlap
- B. `NONE`, with each contract as one chunk
- C. Hierarchical chunking
- D. A different guardrail

<details><summary>Answer</summary>

**Correct: C.** Small child chunks give precise matching and larger parents supply context.
- A is wrong: it strips even more context.
- B is wrong: whole-document embeddings reduce precision and may exceed limits.
- D is wrong: guardrails filter content and do not change retrieved context.
</details>

### Q3 (Select TWO)
A SaaS provider shares one knowledge base among tenants and must prevent cross-tenant retrieval. Which actions are required?

- A. Attach a tenant identifier as document metadata and ingest it
- B. Ask the model in the system prompt to ignore other tenants
- C. Set a higher `numberOfResults`
- D. Enable query decomposition
- E. Apply a server-side metadata filter derived from the authenticated tenant

<details><summary>Answer</summary>

**Correct: A and E.** Documents need the attribute, and trusted code must filter on it for every query.
- B is wrong: prompts are not an access control.
- C is wrong: more results can expose more data.
- D is wrong: it rewrites queries and provides no isolation.
Separate knowledge bases give stronger isolation when policy requires it.
</details>

### Q4
A team must release prompt changes with review and instant rollback, without redeploying code logic. Which solution fits?

- A. Store prompt text in application comments
- B. Edit the draft prompt directly in production
- C. Create a new knowledge base per prompt
- D. Create Prompt Management versions and reference the version ARN from configuration

<details><summary>Answer</summary>

**Correct: D.** Immutable versions with a configurable ARN give controlled promotion and rollback.
- A is wrong: comments are not executed or governed.
- B is wrong: a mutable draft breaks reproducibility.
- C is wrong: knowledge bases hold data, not prompt releases.
</details>

### Q5
Retrieval tests show the correct passage appears around position 15 of 20, but only the top 5 reach the model. What is the best change?

- A. Add a reranking model over the 20 candidates and pass the top 5
- B. Reduce `numberOfResults` to 3
- C. Switch to a model with a lower temperature
- D. Delete and recreate the S3 bucket

<details><summary>Answer</summary>

**Correct: A.** Reranking reorders a broad candidate set by relevance.
- B is wrong: the correct passage would then never be retrieved.
- C is wrong: it does not change ranking.
- D is wrong: storage recreation has no effect on relevance.
</details>
