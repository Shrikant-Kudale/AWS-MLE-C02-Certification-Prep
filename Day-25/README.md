# Day 25: Model Monitor, Drift Detection and SageMaker Clarify

**Curriculum date:** 2026-10-25 (schedule label)
**Domain 4:** Operating, Monitoring, and Securing ML and AI Solutions (24%)
**Task 4.1:** Monitor model inference (data drift, model quality, bias drift, feature attribution drift)

## Availability change (read first)

AWS documentation states that **Amazon SageMaker Model Monitor** and **Amazon SageMaker Clarify** are **no longer open to new customers**; the AWS service availability announcement of June 2026 gives **July 30, 2026** as the effective date. Existing customers can continue to use them, security and availability work continues, and no new features are planned. The suggested replacements are open-source tooling (Evidently, SHAP, `fmeval`) with MLflow, CloudWatch, SNS, EventBridge and QuickSight, plus Bedrock Evaluations for foundation models. The concepts and APIs can still appear in MLA-C02 questions, so learn both. Verify the current status before designing anything new.

## Architecture guide

```mermaid
flowchart LR
  C[Client] --> E[Real-time endpoint]
  E -->|DataCaptureConfig| S[(S3 capture JSONL)]
  T[(Training data)] --> B[Baseline job] --> BS[statistics.json + constraints.json]
  GT[(Ground truth labels)] --> M
  S --> M[Scheduled processing job]
  BS --> M
  M --> R[constraint_violations.json]
  M --> CW[CloudWatch metrics and alarms]
  CW --> EB[EventBridge] --> P[Retraining pipeline]
```

### The four monitors

| Monitor (SDK class) | Question answered | Baseline input | Needs ground truth? |
|---|---|---|---|
| Data quality (`DefaultModelMonitor`) | Did the inputs change (types, nulls, ranges, distribution)? | Training features | No |
| Model quality (`ModelQualityMonitor`) | Did accuracy, F1, AUC or RMSE degrade? | Predictions plus labels | Yes, merged by event ID or inference ID |
| Bias drift (`ModelBiasMonitor`, Clarify) | Did fairness metrics across a facet move? | Labeled data, `BiasConfig` | Yes, for post-training metrics |
| Feature attribution drift (`ModelExplainabilityMonitor`, Clarify) | Did SHAP feature importance ranking change? | `SHAPConfig` baseline | No |

### Artifacts

- `statistics.json`: per-feature descriptive statistics from the baseline (counts, missing values, mean, standard deviation, min, max, distribution sketches). It describes the data; it is not a rule set.
- `constraints.json`: the rules to enforce (inferred type, completeness, non-negativity, allowed categorical domain, distribution comparison threshold). **Review and edit it**; the suggested values reflect only the baseline sample. `constraints.json` in this folder is an annotated-by-this-README example.
- `constraint_violations.json`: output of a monitoring execution, listing the feature, check type (for example `data_type_check`, `completeness_check`, `baseline_drift_check`, `missing_column_check`) and description.

### Key mechanics

- **Data capture** is set on the endpoint configuration (`DataCaptureConfig`, sampling percentage, input and output capture). Batch transform can also be monitored.
- **Schedules** use cron expressions: `CronExpressionGenerator.hourly()` or `.daily()`. Hourly is the shortest recurring interval; a one-time on-demand run uses `NOW`. Executions start within a window after the scheduled time, not exactly on it. An execution that finds no captured data or no labels fails or is skipped, so align `ground truth` delivery with offsets such as `-PT25H`/`-PT1H`.
- **Ground truth** is uploaded by you to a time-partitioned S3 prefix (`yyyy/mm/dd/hh`) as JSON lines keyed by `eventId`. Send `InferenceId` on `InvokeEndpoint` to make the join easy.
- With `enable_cloudwatch_metrics`, data quality metrics appear under `/aws/sagemaker/Endpoints/data-metrics` (for example `feature_baseline_drift_<feature>`), dimensioned by `Endpoint` and `MonitoringSchedule`.

### Drift vocabulary

- **Data (covariate) drift:** P(X) changes.
- **Concept drift:** P(y|X) changes; only labels (model quality) reveal it reliably.
- **Label/prior drift:** P(y) changes.
- **Training-serving skew:** the serving transformation differs from training from day one; fix the pipeline, do not just retrain.

## Service comparison

| Need | Existing Model Monitor/Clarify customer | New account |
|---|---|---|
| Tabular input drift | Data quality monitor | Evidently or custom PSI job + CloudWatch |
| Accuracy decay | Model quality monitor | Scheduled job joining labels, custom metrics |
| Bias metrics | Clarify / bias monitor | pandas or scikit-learn formulas on slices |
| Explainability drift | Explainability monitor | `shap` library, compare mean absolute SHAP |
| LLM quality | Not Model Monitor | Bedrock Evaluations, `fmeval`, LLM-as-judge |
| Runtime content safety | Not Model Monitor | Bedrock Guardrails |
| Latency and errors | CloudWatch (Day 26) | CloudWatch (Day 26) |

## Exam traps

- Model Monitor **detects**; it does not retrain or roll back by itself. Add an alarm and EventBridge.
- Model quality monitoring without ground truth is impossible. If labels arrive weeks later, use data or attribution drift as an early proxy.
- CloudWatch latency and error metrics do not detect drift.
- Clarify pre-training metrics (CI, DPL) describe data; post-training metrics (DPPL, DI) describe model behavior.
- A baseline built on non-representative data causes alert noise. Re-baseline after an approved retrain.
- Built-in data quality monitoring expects tabular data (flattened CSV or JSON); use preprocessing scripts to adapt payloads.

## Enterprise use case

A lender scores loan applications. Inputs are monitored hourly, bias and attribution drift daily on the protected facet, and model quality weekly once repayment labels arrive (a proxy label of early delinquency). Breaches raise an SNS notification to model risk; retraining is triggered by pipeline, but promotion requires manual approval in the Model Registry.

## Lab

Files: `monitor_schedules.py` (existing customers, SDK v2), `drift_check.py` (open alternative that works in any account), `constraints.json`.

1. Deploy a CSV endpoint with data capture (Day 31 shows one) and send traffic.
2. Existing customers: `python monitor_schedules.py baseline ...`, then `schedule`, then inspect violations in S3.
3. Anyone: `python drift_check.py --baseline s3://... --current-prefix s3://... --namespace Lab/Drift --endpoint NAME`.
4. Alarm on `MaxPSI`. A PSI above about 0.2 is a common rule of thumb for significant shift; calibrate it on your data.

**Cost and cleanup:** schedules start billable processing jobs repeatedly, and endpoints bill while running. Run `python monitor_schedules.py cleanup --endpoint NAME`, delete the endpoint, and expire capture data in S3. Custom CloudWatch metrics and alarms are also billable.

## Practice questions

**Q1.** A fraud model receives labels 30 days after each prediction. The team wants an early warning within hours when behavior may be degrading. What should they monitor first?

A. Model quality monitoring with an hourly schedule
B. `Invocation5XXErrors`
C. Data quality (input distribution) drift against the training baseline
D. Pre-training bias metrics on the original training set

<details><summary>Answer</summary>

**C.** Input drift needs no labels and can run hourly.
A is wrong: model quality needs ground truth, which is not available for 30 days. B is wrong: server errors measure availability, not prediction behavior. D is wrong: it re-measures static training data and never changes.
</details>

**Q2.** A data quality schedule flags a feature as violating because a new, valid category appeared. What is the correct fix?

A. Review and update the baseline constraints (or re-baseline) to include the category
B. Delete `statistics.json` so no comparison occurs
C. Increase the endpoint instance count
D. Switch to a model quality monitor

<details><summary>Answer</summary>

**A.** Constraints are editable rules and must reflect legitimate data evolution; confirm the model can handle the category too.
B is wrong: removing baseline artifacts breaks the monitor rather than fixing the rule. C is wrong: capacity is unrelated. D is wrong: it measures a different thing and needs labels.
</details>

**Q3.** Which pairing correctly describes the baseline outputs?

A. `constraints.json` stores captured requests; `statistics.json` stores IAM policy
B. `statistics.json` lists violations; `constraints.json` stores model weights
C. `constraint_violations.json` is the baseline; `statistics.json` is the alert
D. `statistics.json` describes feature distributions; `constraints.json` defines the checks and thresholds

<details><summary>Answer</summary>

**D.**
A is wrong: captured requests are data capture files. B is wrong: violations are in `constraint_violations.json` and neither file holds weights. C is wrong: violations are an execution output, not the baseline.
</details>

**Q4.** An existing customer must detect when a model begins relying far more on postal code than it did at launch, without waiting for labels. Which is most appropriate?

A. Model quality monitor
B. Feature attribution drift monitor using SHAP
C. CloudWatch `ModelLatency` anomaly detection
D. Amazon Inspector

<details><summary>Answer</summary>

**B.** It compares SHAP-based importance against the baseline and needs no labels.
A is wrong: it measures accuracy metrics and needs labels. C is wrong: latency says nothing about feature reliance. D is wrong: Inspector finds software vulnerabilities.
</details>

**Q5.** A company opens a brand-new AWS account in November 2026 and needs scheduled drift detection for a tabular endpoint. Which approach aligns with current AWS guidance?

A. Create a Model Monitor schedule, which is open to every account
B. Use Bedrock Guardrails to measure feature drift
C. Enable data capture and run a scheduled open-source or custom drift job that publishes CloudWatch metrics and alarms
D. Use Bedrock model invocation logging on the SageMaker endpoint

<details><summary>Answer</summary>

**C.** Model Monitor is closed to new customers; data capture plus Evidently or custom checks is the documented direction.
A is wrong because of the availability change. B is wrong: Guardrails filters foundation model content. D is wrong: that logging covers Bedrock invocations, not SageMaker tabular endpoints.
</details>
