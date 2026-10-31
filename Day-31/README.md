# Day 31: Capstone, an Enterprise ML and Generative AI Platform

**Curriculum date:** 2026-10-31 (schedule label)
**Domains:** 1 to 4
**Tasks:** End-to-end integration

## Reference architecture

```mermaid
flowchart LR
  S[Sources] --> I[Kinesis / Glue] --> D[(S3 + Feature Store)]
  D --> Q[Data quality gate] --> P[SageMaker Pipeline: XGBoost] --> R[Model Registry]
  R -->|Approved| X[Step Functions deploy] --> E[Endpoint]
  K[(S3 knowledge/)] --> KB[Bedrock Knowledge Base]
  U[User] --> A[assistant.py] --> E
  A --> KB
  A --> G[Guardrail]
  E --> M[Drift check + CloudWatch alarm] -->|ALARM| P
```

The application scores a customer with the endpoint, retrieves policy text from the knowledge base, and generates an answer under a guardrail. This deterministic orchestration replaces an agent; for an agentic variant see Day 12 and its availability note about Bedrock Agents Classic.

## Build order

| Step | Deliverable | Source |
|---|---|---|
| 1 | Domain, KMS, bucket, endpoints, knowledge base | `Day-20/ml-platform.yaml` |
| 2 | Ingestion and catalog | `Day-03/ingestion_stack.yaml` |
| 3 | Features | `Day-06/feature_store.py` |
| 4 | Data quality gate | `Day-07/glue_dq_gate.py` |
| 5 | Pipeline and model registration | `Day-22/pipeline.py` |
| 6 | First endpoint from an approved model | `Day-17`, `Day-21` |
| 7 | Guardrail and published version | `Day-29/guardrail.py` |
| 8 | Drift metric and alarm | `Day-25/drift_check.py`, `capstone-alarm.yaml` |
| 9 | Automated retraining, deploy, refresh | `Day-23/retraining-stack.yaml` |
| 10 | Application | `assistant.py` |

Use the same names throughout: the pipeline's model package group must equal `ModelPackageGroupName` in step 9, and the stack 1 outputs supply `DataBucketName`, `KnowledgeBaseId` and `DataSourceId`. Enable EventBridge notifications on that bucket. Check that each role can access the Day 20 KMS key.

`capstone-alarm.yaml` alarms on a custom metric `DriftedFeatures` in a namespace you choose; `publish_drift.py` publishes it from the count of drifted features that your drift report finds. Pass the alarm name to step 9.

## Design decisions

| Decision | Choice | Alternative and trigger |
|---|---|---|
| Hosting | Real-time endpoint | Serverless for spiky, light traffic |
| Release | Registry approval | Full auto-approval only with strong gates |
| GenAI knowledge | RAG | Fine-tuning for style or task behavior |
| Orchestration | Pipelines plus Step Functions | MWAA for existing Airflow estates |
| Monitoring | Own drift job and CloudWatch | Model Monitor for existing customers |

## Exam traps and enterprise use

A telecom uses churn scores plus grounded retention-policy answers. Do not retrain automatically into production without gates, do not send unnecessary PII to the model, and version data, model, prompt and guardrail together.

## Lab, cost and cleanup

```bash
python publish_drift.py --region R --namespace Capstone --count 0
python assistant.py --region R --endpoint E --features "34,2,79.5" --knowledge-base-id KB \
  --model-id M --guardrail-id G --guardrail-version 1 --question "What retention offer applies?"
```

Features must match the training column order without the label. Clean up in reverse: automation stack, alarm, endpoint and configurations, pipeline and feature group, guardrail, knowledge base stack, then retained buckets and keys once data is no longer needed.

## Scenario questions

### Q1
Drift is detected. What is the safest automated response?

A. Overwrite the production model
B. Disable monitoring
C. Retrain, evaluate, register and require approval before rollout
D. Increase instance size

<details><summary>Answer</summary>

**C.** It keeps quality gates.
A skips validation. B hides the issue. D changes capacity only.
</details>

### Q2
Policy documents change daily and answers must cite current text.

A. RAG with ingestion triggered by document changes
B. Daily continued pre-training
C. A larger endpoint
D. Longer log retention

<details><summary>Answer</summary>

**A.** Retrieval stays current and traceable.
B is costly and weak for citations. C and D do not update knowledge.
</details>

### Q3
Which artifact set best supports reproducing a release?

A. Only the endpoint name
B. Only source code
C. Only evaluation screenshots
D. Versioned data, code, model package, prompt and guardrail

<details><summary>Answer</summary>

**D.** Each affects behavior.
A, B and C each omit key inputs.
</details>

### Q4
Model approval must update the endpoint with automatic rollback on errors.

A. Delete and recreate the endpoint
B. Update with a blue/green deployment configuration and CloudWatch rollback alarms
C. Edit the container on running instances
D. Use batch transform

<details><summary>Answer</summary>

**B.** Traffic shifting limits impact and rolls back.
A causes downtime. C is unmanaged. D is offline.
</details>

### Q5 (choose TWO)
Which reduce sensitive data exposure in the assistant?

A. Send the whole customer table as context
B. Pass only needed fields to the model
C. Make the bucket public
D. Apply sensitive information filters
E. Disable encryption

<details><summary>Answer</summary>

**B and D.** Minimization and filtering reduce exposure.
A, C and E increase it.
</details>
