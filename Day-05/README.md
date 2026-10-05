# Day 05: Transformation, Feature Engineering, and GenAI Data Preparation

**Curriculum date:** 2026-10-05 (schedule label)
**Domain:** 1, Data preparation for ML and AI
**Task:** 1.2 Perform data transformation, feature engineering, and pre-processing

## Architecture guide

```
 S3 raw ----> AWS Glue PySpark job ----> S3 curated (Parquet) ----> training / Feature Store
    |
    +--> documents (JSONL) --> SageMaker Processing job (text_prep.py)
                                  |  1. mask PII (Amazon Comprehend)
                                  |  2. chunk with overlap + metadata  --> RAG ingestion
                                  |  3. build tuning records (JSONL)   --> FM fine-tuning
 interactive exploration: SageMaker Data Wrangler (in SageMaker Canvas)
```

## Tabular feature engineering

| Technique | Use | Caution |
|---|---|---|
| Standardization (z-score) | Gradient-based and distance-based models | Fit on training data only |
| Min-max scaling | Bounded inputs | Sensitive to outliers |
| Log transform | Right-skewed positive values | Handle zeros (log1p) |
| One-hot encoding | Low-cardinality categories | Explodes with high cardinality |
| Target encoding | High cardinality | Leakage unless computed out of fold |
| Binning | Non-linear effects | Loses resolution |
| Cyclical sine/cosine | Hour, weekday | Keeps period boundaries adjacent |

Tree-based models generally do not need scaling. Split before fitting any transform; for time series, split by time.

## Service decision table

| Need | SageMaker Data Wrangler (Canvas) | Glue ETL | SageMaker Processing | EMR | Lambda |
|---|---|---|---|---|---|
| Visual, low-code exploration | Best | Glue Studio visual jobs | No | No | No |
| Large serverless Spark ETL with catalog | No | Best | Spark processor is possible | EMR Serverless also fits | No |
| Custom Python or ML libraries in an ML pipeline | Exported steps | Possible | Best | Possible | Small payloads only |
| Full cluster and framework control | No | No | Limited | Best | No |
| Per-event lightweight transform | No | No | No | No | Best |

AWS Glue DataBrew is a separate visual preparation tool. Check current availability for any visual tool before adopting it.

## Embeddings and tokenization

- A **tokenizer** converts text to tokens (word pieces or subwords). Limits and billing are in tokens, and each model tokenizes differently. Word counts are only an approximation; some Bedrock models support the `CountTokens` API.
- **Embedding configuration** choices: model, output dimension, normalization, query versus document purpose, language coverage and modality.
- **Domain augmentation** for text: synonym or terminology substitution, back-translation and synthetic examples, always validated so labels remain correct.

## Preparing documents for RAG

| Chunking strategy | Description | Good for |
|---|---|---|
| Fixed size with overlap | Token windows | Simple baseline |
| Structure aware | Split at headings and paragraphs | Manuals and policies |
| Hierarchical (parent and child) | Retrieve small, return larger parent | Precision plus context |
| Semantic | Split where meaning shifts | Mixed prose; extra compute |
| No chunking | One document per vector | Already short items |

Small chunks improve precision but can lose context; large chunks dilute the embedding. Extract metadata (title, section, date, access level) for filtering. Bedrock Knowledge Bases offers fixed-size, hierarchical, semantic and no-chunking options, plus custom Lambda transformation. Evaluate with real questions.

## Masking, redaction, and anonymization

- **Masking** replaces values with placeholders; **redaction** removes them; **tokenization/pseudonymization** substitutes consistent surrogates and keeps a protected mapping; **anonymization** makes re-identification impractical.
- Tools: Comprehend PII detection for text, Textract plus Comprehend for documents, Glue sensitive data detection for tables, Macie to discover sensitive data in S3, Bedrock Guardrails sensitive information filters at inference.
- Mask **before** embedding or training. A model or index that has absorbed PII is hard to clean.
- Automated detection misses cases; sample and review.

## FM customization data

| Approach | Data needed |
|---|---|
| Supervised fine-tuning | Labeled prompt and response examples (JSONL) |
| Continuous pre-training | Unlabeled domain text |
| Distillation | Representative prompts (optionally logged invocations); a teacher model produces responses |
| Preference or reinforcement tuning | Ranked responses or a reward function |

The required schema depends on the model and service. Many Bedrock text models, including Amazon Nova, use a conversation format with `schemaVersion` set to `bedrock-conversation-2024`; others expect `prompt` and `completion`. Check the model's documentation. Keep a held-out validation set and deduplicate across splits.

Fine-tuning with custom datasets as a named skill was reworded: it is **de-emphasized in C02** under Task 2.2, while data preparation for tuning is now explicit in Task 1.2.

## Exam traps

- Fitting scalers or encoders on all data leaks test information.
- RAG, not fine-tuning, is the usual answer for frequently changing facts.
- Glue job bookmarks process new data only; reset them to reprocess.
- `coalesce(1)` on large data removes parallelism.
- Data Wrangler suits interactive preparation; production runs need exported, repeatable jobs.

## Enterprise use case

A hospital network masks identifiers in discharge notes, chunks them by section with department metadata, and indexes them for clinician search. Structured encounter data flows through Glue into curated Parquet for readmission models.

## Lab

Files: `glue_etl_job.py`, `text_prep.py`, `run_processing.py`.

1. Upload `glue_etl_job.py` to S3 and create a Glue 4.0 or later Spark job. Pass `--input_path`, `--output_path`, `--key_column`, `--timestamp_column`.
2. Prepare documents as JSONL with `id`, `title`, `text`, optional `question` and `answer`.
3. `python run_processing.py --role-arn <role> --input-s3 s3://bucket/docs/ --output-s3 s3://bucket/prepared/ --region us-east-1`
4. The role needs access to those prefixes and `comprehend:DetectPiiEntities`.
5. Review `chunks.jsonl`, `tuning.jsonl` and `report.json`.
6. Cleanup: delete the Glue job and S3 outputs. Processing instances stop when the job ends.

**Cost warning:** Glue DPU time, processing instance time, Comprehend per-character charges and S3 storage are billable. Start with a small sample.

## Scenario questions

### Question 1
A model scores far higher offline than in production. The pipeline standardized features using the full dataset before splitting. What should change?

- A. Increase the instance size
- B. Fit the scaler on the training split and apply it to validation, test and inference
- C. Fit a separate scaler on each inference batch
- D. Remove the test split

<details><summary>Answer and rationale</summary>

**Answer: B**

- A is wrong: compute does not fix leakage.
- B is correct: it avoids leakage and keeps training and serving consistent.
- C is wrong: it creates training-serving skew.
- D is wrong: evaluation becomes less trustworthy.
</details>

### Question 2
A support assistant must answer from policy documents that change daily, with citations. Which preparation approach fits?

- A. Fine-tune a model nightly on all policies
- B. Continuous pre-training weekly
- C. One-hot encode the documents
- D. Chunk documents with metadata, embed them and refresh the retrieval index

<details><summary>Answer and rationale</summary>

**Answer: D**

- A is wrong: costly and gives no reliable citations.
- B is wrong: stale between runs and not source-attributable.
- C is wrong: it does not capture meaning for retrieval.
- D is correct: RAG updates quickly and links answers to sources.
</details>

### Question 3
Customer emails containing names and account numbers will be used for fine-tuning. What is the best action?

- A. Detect and mask PII before creating the training dataset, then review samples
- B. Train first and filter outputs only
- C. Rely on S3 encryption
- D. Lower the temperature

<details><summary>Answer and rationale</summary>

**Answer: A**

- A is correct: sensitive values never reach the model.
- B is wrong: the model may memorize data and filters can miss it.
- C is wrong: encryption protects storage, not content used in training.
- D is wrong: sampling settings are not a privacy control.
</details>

### Question 4
Retrieval returns very small chunks that lack the surrounding context needed to answer. Which strategy helps most?

- A. Reduce chunk size further
- B. Remove all metadata
- C. Hierarchical chunking that matches on child chunks and returns parents
- D. Switch to CSV input

<details><summary>Answer and rationale</summary>

**Answer: C**

- A is wrong: it loses more context.
- B is wrong: filtering gets worse.
- C is correct: it combines precise matching with broader context.
- D is wrong: file format does not fix chunk context.
</details>

### Question 5
Which TWO are suitable for a repeatable Python preprocessing step in a SageMaker pipeline or large catalog-based ETL? (Select TWO.)

- A. A manual notebook run on a laptop
- B. SageMaker Processing job
- C. Editing files in the S3 console
- D. Amazon Polly
- E. AWS Glue Spark job

<details><summary>Answer and rationale</summary>

**Answers: B, E**

- A is wrong: not repeatable or governed.
- B is correct: managed, scriptable and a native pipeline step.
- C is wrong: manual and unauditable.
- D is wrong: it synthesizes speech.
- E is correct: serverless Spark integrated with the Data Catalog.
</details>
