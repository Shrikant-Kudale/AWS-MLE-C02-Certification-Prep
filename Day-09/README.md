# Day 09 - Built-in Algorithm Decision Matrix and SageMaker SDK Estimators

**Curriculum date:** 2026-10-09 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.1:** Choose a modeling approach

## Objectives

- Map a business problem and data shape to XGBoost, LightGBM, CatBoost, Linear Learner, DeepAR, Random Cut Forest (RCF) or BlazingText.
- Know the input format, key hyperparameters and compute profile of each.
- Launch them with the SageMaker Python SDK v2 (`sagemaker>=2,<3`).

## Architecture guide

```mermaid
flowchart TD
    A[Business problem] --> B{Pretrained AWS AI service or FM already solves it?}
    B -- yes --> S[Use managed service or Amazon Bedrock]
    B -- no --> C{Data type}
    C -- tabular, labeled --> D{Need linear, explainable baseline?}
    D -- yes --> LL[Linear Learner]
    D -- no --> E{Many categorical columns?}
    E -- yes --> CB[CatBoost]
    E -- no, very large --> LG[LightGBM]
    E -- general --> XG[XGBoost]
    C -- many related time series --> DA[DeepAR]
    C -- unlabeled, find outliers --> RC[Random Cut Forest]
    C -- raw text --> BT[BlazingText]
```

Training flow: S3 channels -> training job (algorithm container) -> `model.tar.gz` in S3 -> endpoint, batch transform or Model Registry.

## Decision matrix

| Algorithm | Problem | Training input | Key hyperparameters | Compute |
|---|---|---|---|---|
| XGBoost | Classification, regression, ranking | CSV (label first, no header), LIBSVM, Parquet, recordIO-protobuf | `num_round` (required), `max_depth`, `eta`, `subsample`, `scale_pos_weight` | CPU memory-optimized or general; GPU supported |
| LightGBM | Large tabular classification/regression | CSV, label first | `num_boost_round`, `num_leaves`, `learning_rate`, `min_data_in_leaf` | CPU, memory-bound |
| CatBoost | Tabular with high-cardinality categoricals | CSV, label first, categorical index file | `iterations`, `depth`, `learning_rate`, `l2_leaf_reg` | CPU, memory-bound |
| Linear Learner | Binary/multiclass classification, regression | recordIO-protobuf or CSV | `predictor_type` (required), `binary_classifier_model_selection_criteria`, `l1`, `wd` | CPU or GPU |
| DeepAR | Probabilistic forecasting across related series, including cold start | JSON Lines or Parquet with `start`, `target`, optional `cat`, `dynamic_feat` | `time_freq`, `prediction_length`, `context_length`, `epochs` | CPU or GPU |
| Random Cut Forest | Unsupervised anomaly score | recordIO-protobuf or CSV with `label_size=0` | `feature_dim` (required), `num_trees`, `num_samples_per_tree` | CPU |
| BlazingText | Word2Vec embeddings or fast text classification | One sentence per line; supervised lines start with `__label__` | `mode` (required), `vector_dim`, `word_ngrams` | CPU, or a single GPU for some modes |

### Choosing between look-alikes

| Situation | Prefer | Why |
|---|---|---|
| Regulators need coefficient-level explanation | Linear Learner | Linear weights are directly interpretable |
| Non-linear feature interactions | Gradient boosting | Trees capture interactions without manual crosses |
| One long series, classic seasonality | Classical statistical model | DeepAR gains its edge from many related series |
| Hundreds of related series, new items | DeepAR | Learns a global model and uses categorical features |
| Anomalies with no labels | RCF | Supervised models need labels |
| Anomalies with reliable labels | XGBoost with class weighting | Labels carry more signal than isolation |
| Text meaning for RAG or semantic search | Bedrock embedding model | Word2Vec gives static word vectors only |

## SageMaker SDK notes

- `Estimator` with `image_uris.retrieve(<framework>, region, version)` covers XGBoost, Linear Learner, DeepAR (`forecasting-deepar`), RCF (`randomcutforest`) and BlazingText.
- LightGBM and CatBoost are consumed here through `JumpStartEstimator` with a JumpStart `model_id`.
- `TrainingInput` sets `content_type`, `input_mode` (`File`, `Pipe`, `FastFile`) and `distribution` (`FullyReplicated` or `ShardedByS3Key`).
- `fit(wait=False)` returns immediately; monitor with `describe_training_job`.

C02 de-emphasizes bring-your-own-container; prefer built-in algorithms, script mode and JumpStart in answers. Several SageMaker AI features (for example Clarify and Model Monitor) are now closed to new customers, so check the current availability pages before designing around any feature.

## Exam traps

1. CSV for built-in algorithms: no header row, label in the first column. RCF training CSV has no label (`label_size=0`).
2. Accuracy is the wrong selection metric for imbalanced data. Set `scale_pos_weight` (XGBoost) or `positive_example_weight_mult` and a precision/recall criterion (Linear Learner).
3. DeepAR `prediction_length` is the forecast horizon; `context_length` is how much history the network sees. The test channel contains the full series including the horizon.
4. RCF outputs a score, not a yes/no label. You choose the threshold.
5. BlazingText is not a transformer; it will not capture long-range context.
6. XGBoost is memory-bound on CPU, so a memory-optimized or general instance usually beats compute-optimized.
7. Linear Learner needs shuffled data and benefits from normalization (enabled through `normalize_data`).

## Enterprise use case

A retailer runs four models on one platform: LightGBM for churn over 80 million rows, CatBoost for return fraud with store and SKU identifiers, DeepAR for weekly demand across 40,000 SKUs (new SKUs borrow patterns via the `cat` feature), and RCF on point-of-sale telemetry to flag unusual terminals. Each job uses a scoped execution role, KMS-encrypted S3 output and Model Registry approval before deployment.

## Lab

Files: `train_builtin.py`, `algorithm_matrix.json`.

1. Review `algorithm_matrix.json`.
2. Prepare data in S3 in the format listed for your algorithm.
3. Launch a job:

```bash
python train_builtin.py train --algorithm xgboost --role-arn <ROLE_ARN> \
  --train-s3 s3://<bucket>/churn/train/ --validation-s3 s3://<bucket>/churn/val/ \
  --output-s3 s3://<bucket>/models/ --region <region> \
  --hp objective=binary:logistic --hp num_round=100 --hp eval_metric=aucpr
```

4. Check status with `python train_builtin.py status --job-name <name> --region <region>`.
5. Repeat for `deepar` with `--hp time_freq=D --hp prediction_length=14 --hp context_length=28 --hp epochs=20`.

## Cost and cleanup

Training bills per instance second while the job runs; a `--max-run` cap limits runaway jobs. No endpoint is created. Stop an in-flight job with `python train_builtin.py stop --job-name <name> --region <region>` and delete the S3 model artifacts and datasets when finished. CloudWatch log groups also persist.

## Scenario questions

### Q1
A bank must predict loan default. Auditors require that each feature's effect be directly readable from the model parameters. Which approach fits best?

- A. XGBoost with deep trees
- B. Linear Learner with a binary classifier predictor type
- C. Random Cut Forest
- D. BlazingText supervised mode

<details><summary>Answer</summary>

**Correct: B.** A linear model exposes one coefficient per feature, which satisfies the readability requirement.
- A is wrong: boosted tree ensembles need post-hoc methods such as SHAP to explain.
- C is wrong: RCF is unsupervised anomaly scoring and ignores the default label.
- D is wrong: BlazingText supervised mode classifies text, not numeric tabular records.
</details>

### Q2
A company forecasts daily demand for 12,000 products, many launched recently with little history. Which solution needs the least custom modeling and handles new products best?

- A. One ARIMA model per product
- B. Linear Learner regression per product
- C. DeepAR trained jointly on all series with product category as a categorical feature
- D. RCF on the combined series

<details><summary>Answer</summary>

**Correct: C.** DeepAR learns a global model across related series and uses categorical features to inform short-history items.
- A is wrong: per-series models cannot borrow strength for new products and are costly to manage.
- B is wrong: per-product regression has the same sparse-history problem and needs manual lag features.
- D is wrong: RCF scores anomalies and does not forecast.
</details>

### Q3
An ML engineer trains RCF using a CSV file in S3 and the job fails while parsing input. The data has 20 numeric columns and no label. What is the correct fix?

- A. Add a dummy label as the last column
- B. Convert the file to JSON Lines
- C. Add a header row naming all columns
- D. Set the channel content type to `text/csv;label_size=0` and `feature_dim` to 20

<details><summary>Answer</summary>

**Correct: D.** RCF must be told no label column exists, and `feature_dim` must match the column count.
- A is wrong: a trailing dummy column would be treated as a feature and break the dimension.
- B is wrong: RCF training accepts CSV or recordIO-protobuf, not JSON Lines.
- C is wrong: built-in algorithm CSV input must not include a header.
</details>

### Q4 (Select TWO)
A fraud dataset has 0.3% positives. The team uses XGBoost. Which changes best improve evaluation and training focus on the minority class?

- A. Set `scale_pos_weight` to roughly the negative-to-positive ratio
- B. Use `eval_metric=aucpr` for validation
- C. Optimize `error` (accuracy) as the objective metric
- D. Remove 99% of the positive rows to reduce noise
- E. Switch to BlazingText

<details><summary>Answer</summary>

**Correct: A and B.** Class weighting raises the cost of missing positives, and PR-AUC reflects performance on the rare class.
- C is wrong: predicting all negatives yields 99.7% accuracy.
- D is wrong: discarding the scarce class removes the signal.
- E is wrong: BlazingText is a text algorithm.
</details>

### Q5
A marketplace has tabular data dominated by categorical columns with thousands of distinct values. The team wants strong accuracy without manually one-hot encoding. Which choice fits?

- A. CatBoost
- B. Linear Learner with one-hot encoding
- C. RCF
- D. DeepAR

<details><summary>Answer</summary>

**Correct: A.** CatBoost handles categorical features natively using ordered target statistics.
- B is wrong: it requires the manual encoding the team wants to avoid and creates very wide input.
- C is wrong: RCF does not do supervised prediction.
- D is wrong: DeepAR is for time series forecasting.
</details>
