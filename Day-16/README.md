# Day 16 - Model Evaluation: Classical Metrics, Bias, Explainability and Generative AI

**Curriculum date:** 2026-10-16 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.3:** Evaluate model performance

## Objectives

- Choose ROC-AUC or PR-AUC and a sound cross-validation scheme.
- Interpret post-training bias metrics and SHAP.
- Use BLEU, ROUGE, BERTScore, Bedrock model and RAG evaluation, LLM-as-judge and human review.

## Availability note

**Amazon SageMaker Clarify is no longer open to new customers.** Existing customers continue to use it; no new features are planned. AWS suggests computing bias metrics with pandas/scikit-learn, using the `shap` library, and using `fmeval` or Amazon Bedrock Evaluations for LLMs. The exam may still test Clarify concepts.

## Architecture guide

```mermaid
flowchart LR
  H[(Held-out data)] --> P[Predictions]
  P --> M[Performance metrics]
  P --> B[Bias by group]
  P --> X[SHAP]
  G[(Prompt dataset in S3)] --> E[Bedrock evaluation job]
  E --> A[Programmatic] & J[Judge model] & HU[Human work team]
  M & B & X & E --> GATE{Quality gate} --> R[Model Registry approval]
```

## Classical metrics

| Metric | Use when | Caveat |
|---|---|---|
| Precision | False positives are costly | Threshold dependent |
| Recall | Missed positives are costly | Threshold dependent |
| F1 / F-beta | Balance both, weighting with beta | Ignores true negatives |
| ROC-AUC | Ranking quality with moderate balance | Can look strong when positives are rare |
| PR-AUC (average precision) | Rare positive class matters | Baseline equals prevalence, so compare accordingly |
| RMSE / MAE | Regression | RMSE punishes large errors more |

Choose the threshold from business cost on validation data, then report test performance.

| Cross-validation | Use |
|---|---|
| Stratified k-fold | Imbalanced classification |
| Group k-fold | Same customer or patient must not span folds |
| Time-series split | Temporal data; train on past, test on future |
| Nested CV | Unbiased estimate while tuning |

Fit scalers, encoders and resampling inside each training fold to avoid leakage.

## Post-training bias and SHAP

| Metric | Meaning (facet a advantaged, facet d disadvantaged) |
|---|---|
| DPPL | Difference in predicted positive rates |
| DI | Ratio of predicted positive rates (d / a); 1 is parity |
| Recall difference (RD) | Equal opportunity gap |
| Accuracy difference (AD) | Accuracy gap |
| DCA / DCR | Conditional acceptance or rejection gaps (observed versus predicted) |
| Treatment equality (TE) | Difference in false negative to false positive ratios |

Fairness definitions can conflict when base rates differ; choose with stakeholders.

**SHAP** assigns each feature an additive contribution to a prediction relative to a baseline. Local values explain one decision; mean absolute values give global importance. It explains model behavior, not causality, and results depend on the background data.

## Generative metrics

| Metric | Measures | Weakness |
|---|---|---|
| BLEU | N-gram precision against references, with brevity penalty; translation | Penalizes valid paraphrase |
| ROUGE | N-gram or subsequence overlap, recall-oriented in classic use; summarization | Surface overlap only |
| BERTScore | Contextual embedding similarity | Similar text can still be factually wrong |

## Bedrock Evaluations

| Method | Metrics | Choose when |
|---|---|---|
| Programmatic | Accuracy (task dependent: BERTScore for summarization, F1 for Q&A), robustness, toxicity | Fast, repeatable baselines |
| LLM-as-judge | `Builtin.Correctness`, `Completeness`, `Faithfulness`, `Helpfulness`, `Coherence`, `Relevance`, `Harmfulness` and more, plus custom metrics | Nuanced quality at scale |
| Human | Custom ratings (thumbs, Likert, ranking) | High stakes, brand tone, judge calibration |
| RAG retrieve-only | `Builtin.ContextRelevance`, `Builtin.ContextCoverage` (needs ground truth) | Isolate retrieval |
| RAG retrieve-and-generate | Correctness, completeness, faithfulness, citation precision and coverage and more | End-to-end quality |

Jobs can also score precomputed responses, so external systems can be evaluated. Judge models have biases (length, position, self-preference): use clear rubrics, a different judge from the candidate where possible, and spot-check against humans. Check region and model support.

## Exam traps

1. High accuracy or ROC-AUC can hide poor precision on rare events.
2. Random folds on time series leak the future.
3. Dropping a protected attribute does not remove bias carried by proxies.
4. High faithfulness does not mean correct: an answer can be faithful to wrong context.
5. Bedrock Evaluations covers foundation models and RAG, not tabular bias or SHAP.

## Enterprise use case

A lender gates releases on PR-AUC, a disparate impact range agreed with compliance, and SHAP reason codes. Its policy assistant must pass faithfulness and context coverage thresholds, with weekly human review of a sample.

## Lab

Files: `classical_eval.py`, `text_metrics.py`, `bedrock_eval_job.py`. Extra packages: `numpy`, `scikit-learn`, `shap`, `sacrebleu`, `rouge-score`, `bert-score`.

```bash
python classical_eval.py --csv data.csv --label y --group-column gender --disadvantaged F
python text_metrics.py --jsonl pairs.jsonl --bertscore
python bedrock_eval_job.py judge --region <r> --job-name <j> --role-arn <arn> --dataset-s3 s3://<b>/p.jsonl \
  --output-s3 s3://<b>/out/ --model-id <candidate> --judge-model-id <judge>
```

`data.csv` needs numeric features, a 0/1 label and the group column. `pairs.jsonl` uses `prediction` and `reference`. Judge dataset lines: `{"prompt":"...","referenceResponse":"..."}`. RAG lines: `{"conversationTurns":[{"prompt":{"content":[{"text":"..."}]},"referenceResponses":[{"content":[{"text":"..."}]}]}]}`. The S3 bucket may need a CORS rule for console use.

## Cost and cleanup

Evaluation jobs bill candidate and judge tokens; human review adds workforce cost. Use small datasets, stop with `bedrock_eval_job.py stop`, then `delete`, and remove S3 outputs. BERTScore downloads a model locally.

## Scenario questions

### Q1
Fraud is 0.1% of transactions and the team cares about the quality of flagged cases. Which summary metric is most informative?

- A. Accuracy
- B. ROC-AUC alone
- C. PR-AUC
- D. RMSE

<details><summary>Answer</summary>

**Correct: C.** It reflects precision and recall on the rare class.
- A is wrong: predicting no fraud scores 99.9%.
- B is wrong: many false positives barely move the false positive rate.
- D is wrong: it targets regression.
</details>

### Q2
Each patient has many scans. Random k-fold gives excellent scores that collapse in production. What should be used?

- A. Group k-fold by patient
- B. More folds with random rows
- C. Evaluate on training data
- D. Oversample before splitting

<details><summary>Answer</summary>

**Correct: A.** It keeps a patient entirely within one fold.
- B is wrong: leakage remains.
- C is wrong: it measures memorization.
- D is wrong: duplicates cross folds and worsen leakage.
</details>

### Q3
A RAG assistant gives answers consistent with retrieved passages, yet misses needed facts. Which evaluation best isolates retrieval?

- A. Toxicity scoring
- B. A retrieve-only job measuring context coverage against ground truth
- C. BLEU on the prompt
- D. Endpoint latency

<details><summary>Answer</summary>

**Correct: B.** Context coverage shows whether retrieved text contains the required information.
- A is wrong: unrelated to missing facts.
- C is wrong: scoring prompts tells nothing about retrieval.
- D is wrong: speed is not completeness.
</details>

### Q4 (Select TWO)
A team must evaluate summaries for factual quality and a regulated tone at scale. Which approaches are appropriate?

- A. ROC-AUC
- B. BLEU as the only gate
- C. R-squared
- D. LLM-as-judge with faithfulness and a custom tone rubric
- E. Periodic human review of samples to calibrate the judge

<details><summary>Answer</summary>

**Correct: D and E.** A rubric-driven judge scales, and humans validate it.
- A is wrong: it is for classifier ranking.
- B is wrong: overlap does not prove factuality or tone.
- C is wrong: it is a regression measure.
</details>

### Q5
A new AWS customer needs per-prediction feature attributions for a tree model. What is the best current approach?

- A. Onboard to SageMaker Clarify
- B. Read endpoint CloudWatch metrics
- C. Use Bedrock model evaluation
- D. Compute SHAP values with the `shap` library in a processing job or inference pipeline

<details><summary>Answer</summary>

**Correct: D.** It is the recommended replacement and uses the same attribution method.
- A is wrong: Clarify is closed to new customers.
- B is wrong: operational metrics do not explain predictions.
- C is wrong: it evaluates foundation models, not tabular attributions.
</details>
