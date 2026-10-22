# Day 22: Amazon SageMaker Pipelines

**Curriculum date:** 2026-10-22 (schedule label)
**Domain:** 3 - Deployment and orchestration | **Task:** 3.3 Orchestrate ML workflows and CI/CD

## Architecture guide

```mermaid
flowchart LR
    P[PrepareData: Processing] --> T[TuneModel: Tuning]
    T --> E[EvaluateModel: Processing + PropertyFile]
    P --> E
    E --> C{CheckAuc: Condition}
    C -- pass --> R[RegisterModel: PendingManualApproval]
    C -- fail --> F[AucTooLow: Fail]
```

A pipeline is a directed acyclic graph. Edges come from **data dependencies**: when one step reads another step's `properties`, order is implied. Use `depends_on` only for ordering with no data flow. A `TrainingStep` suits one configuration; a `TuningStep` runs a hyperparameter tuning job, and `get_top_model_s3_uri` selects the best artifact.

With a `PipelineSession`, calls such as `processor.run`, `tuner.fit` and `model.register` do not start jobs. They return step arguments that run when the pipeline executes.

- **Parameters** (`ParameterString`, `ParameterFloat`) change inputs per execution without editing the definition.
- **Property files and `JsonGet`** let a condition read a metric from a processing output.
- **Model registration** creates a version in a model package group with metrics and an approval status.
- **Caching** (`CacheConfig`) reuses a previous successful step when the compared arguments match and the entry has not expired (`P7D` is seven days).

### The caching pitfall
Caching compares step arguments, such as S3 URIs and hyperparameters, **not the contents** of the objects behind a URI. If new data overwrites the same key, a cached step may be reused. Write new data to new, versioned prefixes and pass the URI as a parameter, or disable caching for that step. Script changes uploaded under a different URI cause a miss; verify the behavior for your SDK version.

The training scripts use the built-in XGBoost 1.7-1 image for processing too, so libraries and model format match. SageMaker Python SDK v3 changed APIs; this code pins `sagemaker>=2,<3`.

## Orchestrator comparison

| Need | SageMaker Pipelines | Step Functions | Amazon MWAA |
|---|---|---|---|
| ML-native steps, lineage, registry | Best | Via integrations | Via operators |
| Branching across many AWS services | Limited (Lambda, callback steps) | Best | Good |
| Existing Airflow DAGs, Python scheduling | No | No | Best |
| Server management | None | None | Managed environment you size |
| Human approval | Registry status, callback step | Task token | Custom sensors or manual tasks |
| Idle cost | No orchestration environment | Pay per use | Environment billed (a serverless option also exists) |

## Exam traps

1. A `ConditionStep` evaluates values; it does not compute metrics. Produce them in an evaluation step.
2. `json_path` must match the report structure exactly, and the property file's `output_name` must match a processing output.
3. `upsert` creates or updates the definition. It does not run it; `start` does.
4. Registering with `PendingManualApproval` does not deploy anything.
5. Retrying a failed execution can resume with `RetryPipelineExecution`; selective execution reruns chosen steps using a prior execution's outputs.
6. The pipeline role needs `iam:PassRole` for the job role.
7. Tune on validation data and gate on a separate test split.

SageMaker Clarify and Model Monitor are no longer open to new customers (2026-07-30). Existing pipelines may use check steps that rely on them; new designs can compute checks in processing steps.

## Enterprise use case

A telecom retrains churn models weekly. The same definition runs in each business unit with parameters for data location and threshold. Unchanged preparation is cached during debugging, failed quality gates alert owners, and each passing model waits in the registry with its metrics for a reviewer.

## Lab

1. Upload a CSV with a binary `label` column and numeric features under a dated S3 prefix.
2. `python pipeline.py upsert --region R --role-arn ARN --bucket B --input-s3 s3://B/data/2026-10-22/`
3. `python pipeline.py start --region R`
4. `python pipeline.py status --region R --execution-arn ARN`
5. Start again unchanged and look for cache hits; then raise `--auc-threshold 0.99` and observe the Fail step.
6. `python pipeline.py delete --region R`; delete model package versions, the group and S3 outputs separately.

**Cost warning:** each uncached execution launches processing and several training jobs. Keep `--max-jobs` small.

## Practice questions

### Q1
A pipeline must register a model only when test F1 exceeds a threshold. Which combination implements this natively?

A. A TuningStep objective only
B. A processing step writing a property file, followed by a ConditionStep using `JsonGet`
C. A caching policy
D. A pipeline parameter named F1

<details><summary>Answer</summary>

**B.** Evaluation produces the metric and the condition branches on it.
- A: optimizes during tuning but does not gate registration on test data.
- C: caching only reuses results.
- D: a parameter supplies input; it measures nothing.
</details>

### Q2
New data overwrites the same S3 key daily, but the cached processing step is reused. What is the best fix?

A. Increase `expire_after`
B. Add more instances
C. Add `depends_on`
D. Write data to a new versioned URI and pass it as a parameter

<details><summary>Answer</summary>

**D.** The argument changes, so the cache misses correctly and lineage is clearer.
- A: keeps stale results longer.
- B: instance count changes are not a data versioning strategy.
- C: affects ordering only.
</details>

### Q3
Which **TWO** statements are true?

A. Referencing a step property creates a dependency
B. `upsert` immediately starts training
C. A model package group holds versions of related models
D. A ConditionStep deploys an endpoint automatically
E. Pipeline parameters require a new definition for each value

<details><summary>Answer</summary>

**A and C.**
- B: it only creates or updates the pipeline.
- D: it chooses which steps run.
- E: values are supplied at execution time.
</details>

### Q4
A team wants Bayesian search over learning rate and depth inside a pipeline and to register the best result. What should it use?

A. A TuningStep and `get_top_model_s3_uri`
B. Several FailSteps
C. One TrainingStep with caching
D. A ProcessingStep that only splits data

<details><summary>Answer</summary>

**A.** The tuning step runs the search and exposes the best model.
- B: FailStep only stops with a message.
- C: trains one configuration.
- D: performs no optimization.
</details>

### Q5
An organization already runs hundreds of Airflow DAGs with non-AWS systems and wants ML retraining in the same scheduler. What is the most suitable orchestrator?

A. SageMaker Pipelines only
B. CodeBuild
C. Amazon MWAA, calling SageMaker AI through operators
D. A cron job on a notebook

<details><summary>Answer</summary>

**C.** It preserves Airflow investment; it can also start SageMaker Pipelines.
- A: cannot replace the cross-system DAG estate.
- B: a build service, not a workflow scheduler.
- D: fragile and unmanaged.
</details>
