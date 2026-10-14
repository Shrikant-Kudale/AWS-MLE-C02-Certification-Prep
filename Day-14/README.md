# Day 14 - Hyperparameter Optimization and Experiment Tracking

**Curriculum date:** 2026-10-14 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.2:** Train, fine-tune and customize models

## Objectives

- Choose grid, random, Bayesian or Hyperband search.
- Use early stopping, warm start and logarithmic scaling correctly.
- Track experiments with managed MLflow on SageMaker AI.

## Architecture guide

```mermaid
flowchart LR
  C[Tuning config: ranges, metric, strategy, limits] --> T[Hyperparameter tuning job]
  T --> J1[Training job] & J2[Training job] & J3[Training job]
  J1 & J2 & J3 -->|metric from logs| T
  T --> B[Best training job]
  T --> L[log_to_mlflow] --> ML[(SageMaker managed MLflow)]
  B --> REG[Model Registry]
```

## Strategy comparison

| Strategy | How it picks | Parallelism | Best for | Watch for |
|---|---|---|---|---|
| Grid | Every combination of categorical values | High | Small discrete space, full coverage | Combinatorial growth |
| Random | Independent samples | Very high, no loss of quality | Wide search, quick baseline | No learning from results |
| Bayesian | Model of results guides next trials | Moderate; high parallelism reduces learning | Expensive trials, limited budget | Sequential nature |
| Hyperband | Multi-fidelity: stops weak trials and reallocates resources | High | Iterative algorithms emitting intermediate metrics | Needs per-epoch metrics; poor fit if early scores mislead |

## Key settings

- **Objective metric:** parsed from logs. Custom code needs `metric_definitions` with a regex. Choose `Maximize` or `Minimize`, and measure on validation data, never the final test set.
- **Scaling type:** `Auto`, `Linear`, `Logarithmic` or `ReverseLogarithmic`. Use logarithmic for values spanning orders of magnitude, such as learning rate 1e-5 to 1e-1 (values must be positive). Reverse logarithmic suits values near 1, such as momentum, within a range from 0 up to below 1.
- **Early stopping:** `early_stopping_type="Auto"` stops jobs unlikely to beat earlier ones. Hyperband has its own stopping, so set early stopping to `Off`.
- **Hyperband resources:** `MinResource` and `MaxResource` are measured in the algorithm's iteration unit such as epochs.
- **Limits:** `max_jobs` and `max_parallel_jobs` bound cost and time.
- **Warm start:** `IdenticalDataAndAlgorithm` or `TransferLearning` reuses knowledge from parent tuning jobs.
- **Random seed:** improves reproducibility of the search.
- **Fewer ranges:** tune the influential parameters and fix the rest.

## Experiment tracking status

**SageMaker Experiments (Classic) is available only in Studio Classic.** AWS recommends the current Studio experience with **MLflow** for new experiments. Old experiment data remains viewable in Studio Classic; moving requires changing code to the MLflow SDK.

| Option | Use | Notes |
|---|---|---|
| Managed MLflow on SageMaker AI (tracking server or serverless MLflow App) | New tracking, comparison, model registry integration | Set the tracking URI to the resource ARN with the `sagemaker-mlflow` plugin |
| Experiments Classic | Reading legacy runs | Do not design new solutions on it |
| CloudWatch metrics | Live job metrics | Not a lineage or comparison system |
| SageMaker Model Registry | Approval and deployment of chosen versions | Complements tracking |

Log parameters, metrics, data version (S3 URI and version ID), code commit, container image and seed so a run can be reproduced.

## Exam traps

1. Linear scaling over 1e-5 to 1e-1 spends nearly all samples near the top of the range.
2. Increasing parallelism does not improve Bayesian results; it can reduce them for the same job count.
3. The objective regex must match log output exactly, or jobs report no metric.
4. Tuning on the test set leaks information.
5. Hyperband plus `Auto` early stopping is not the right combination.
6. A tracking tool does not approve models; the registry workflow does.

## Enterprise use case

A lender tunes XGBoost monthly with Bayesian search warm-started from last month's job, caps spend with `max_jobs`, logs every candidate to MLflow with the dataset version, and promotes the winner only after bias review and a held-out evaluation.

## Lab

Files: `tune_xgboost.py`, `log_to_mlflow.py`. Extra packages: `mlflow`, `sagemaker-mlflow`.

```bash
python tune_xgboost.py start --region <r> --role-arn <arn> --train-s3 s3://<b>/train/ \
  --validation-s3 s3://<b>/val/ --output-s3 s3://<b>/hpo/ --strategy Bayesian --max-jobs 12 --max-parallel 2
python tune_xgboost.py status --region <r> --tuning-job-name <name>
python log_to_mlflow.py --region <r> --tuning-job-name <name> \
  --tracking-arn <mlflow-resource-arn> --experiment churn-hpo
```

Data must be header-less CSV with a binary label in the first column.

## Cost and cleanup

Cost is the sum of every training job. Start small. Stop with `tune_xgboost.py stop`. Delete S3 outputs, and delete or stop a managed MLflow tracking server created for the lab because it bills while running.

## Scenario questions

### Q1
A learning rate must be searched between 0.00001 and 0.1. Which scaling type is best?

- A. Linear
- B. Reverse logarithmic
- C. Logarithmic
- D. Treat it as categorical with one value

<details><summary>Answer</summary>

**Correct: C.** Log scaling samples each order of magnitude fairly.
- A is wrong: samples cluster in the upper part of the range.
- B is wrong: it suits values approaching 1.
- D is wrong: one value is no search.
</details>

### Q2
Each deep learning trial takes hours and logs validation loss every epoch. The team wants to cut wasted compute on poor trials while running many configurations. Which strategy fits?

- A. Grid
- B. Hyperband
- C. Random with a longer maximum runtime
- D. Single manual run

<details><summary>Answer</summary>

**Correct: B.** Hyperband uses intermediate metrics to terminate weak trials and focus resources.
- A is wrong: it exhaustively runs every combination.
- C is wrong: longer limits do not prune poor trials.
- D is wrong: it does not search.
</details>

### Q3
A Bayesian tuning job with 30 jobs ran all 30 in parallel and performed no better than random search. Why?

- A. Few completed results were available to guide later choices
- B. Bayesian search ignores the objective
- C. Log scaling is incompatible with Bayesian search
- D. Parallel jobs cannot report metrics

<details><summary>Answer</summary>

**Correct: A.** With everything launched at once, the model cannot learn sequentially.
- B is wrong: the objective drives Bayesian search.
- C is wrong: they are compatible.
- D is wrong: each job reports its own metric.
</details>

### Q4
A new project needs run comparison and lineage in SageMaker AI Studio. What should the engineer use?

- A. Experiments Classic SDK
- B. A shared spreadsheet
- C. CloudTrail event history
- D. Managed MLflow on SageMaker AI

<details><summary>Answer</summary>

**Correct: D.** It is AWS's recommended path for new experiment tracking.
- A is wrong: it is limited to Studio Classic.
- B is wrong: manual and unreliable.
- C is wrong: it audits API calls, not model metrics.
</details>

### Q5 (Select TWO)
A tuning job shows no objective values for custom training code, and the team worries about overfitting to evaluation data. Which actions are correct?

- A. Define a metric regex that matches the script's log line
- B. Use the final test set as the tuning objective
- C. Optimize a validation metric and keep a separate untouched test set
- D. Remove all logging
- E. Raise `max_parallel_jobs`

<details><summary>Answer</summary>

**Correct: A and C.** The service extracts metrics from logs, and a held-out test set preserves an unbiased estimate.
- B is wrong: it leaks test information.
- D is wrong: no metric can then be parsed.
- E is wrong: parallelism affects neither problem.
</details>
