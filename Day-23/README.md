# Day 23: Event-Driven Orchestration with Step Functions, EventBridge and MWAA

**Curriculum date:** 2026-10-23 (schedule label)
**Domain 3:** Deployment and Orchestration of ML and AI Workflows (24%)
**Task 3.3:** Implement automated orchestration and CI/CD pipelines

## Architecture guide

```text
S3 training/<drop>/_SUCCESS ─┐
CloudWatch drift alarm ──────┴─> EventBridge -> Retrain state machine -> SageMaker Pipeline
Model package Approved ─────────> EventBridge -> Deploy state machine  -> UpdateEndpoint
S3 knowledge/ create or delete ─> EventBridge -> Refresh state machine -> KB ingestion job
```

`retraining-stack.yaml` implements all three workflows. The training marker object starts retraining only after a complete data drop. EventBridge notifications must be enabled on the bucket.

## Orchestrator decision table

| Choose | When | Trade-off |
|---|---|---|
| SageMaker Pipelines | ML steps, lineage, caching, model registration | Centered on SageMaker |
| Step Functions Standard | Cross-service workflows, retries, long waits, approvals | State machine definitions to maintain |
| Step Functions Express | Short, high-volume event processing | Short duration limit; different execution semantics |
| MWAA (managed Airflow) | Existing Airflow DAGs, Python authoring, many external systems | Environment bills while running |
| EventBridge | Routing and scheduling events | Not a workflow engine |

## Design points

- **Model Registry** statuses are `PendingManualApproval`, `Approved` and `Rejected`. A state-change event drives deployment.
- **Callbacks:** `.waitForTaskToken` pauses a workflow for an external decision.
- **Resilience:** use `Retry` with backoff, `Catch` to notify, and dead-letter queues on event targets.
- **Idempotency:** events can arrive more than once, and overlapping retraining runs waste money. Add concurrency control for production.
- **Knowledge base refresh:** documents change independently of models; start an ingestion job and check its result. Only one ingestion job per data source should run at a time.
- **Drift gating:** retrain on a sustained alarm, and still evaluate and approve the candidate before release.

## Exam traps

- S3 arrival of one part file does not mean the dataset is complete.
- Retraining is not deployment; keep an evaluation and approval gate.
- The sample deploy workflow ends once the update request is accepted. Confirm the endpoint reaches `InService` and add rollback alarms (Day 21).

## Enterprise use case

A retailer retrains demand models when nightly data lands, routes candidates to a reviewer, deploys on approval, and refreshes its product knowledge base whenever catalog documents change.

## Lab, cost and cleanup

Deploy with your own values:

```bash
aws cloudformation deploy --template-file retraining-stack.yaml --stack-name day23 \
  --capabilities CAPABILITY_IAM --parameter-overrides DataBucketName=... PipelineName=... \
  DriftAlarmName=... BaselineDataUri=... ModelPackageGroupName=... EndpointName=... \
  ModelExecutionRoleArn=... KnowledgeBaseId=... DataSourceId=... NotificationEmail=...
```

Confirm the SNS email, upload data then the marker, and watch the executions. Pipelines, endpoints and ingestion bill. Delete the stack, then any endpoint, endpoint configurations and models the workflow created.

## Scenario questions

### Q1
A model approval in the registry must start deployment with minimal custom code. What fits?

A. A cron job polling the registry
B. An EventBridge rule on the model package state change that targets Step Functions
C. An S3 lifecycle rule
D. A CloudTrail digest reviewed daily

<details><summary>Answer</summary>

**B.** The service emits the event and the rule routes it.
A adds polling and code. C manages objects. D is audit evidence, not automation.
</details>

### Q2
A team has hundreds of Airflow DAGs and wants a managed service with little rewriting.

A. Step Functions Express
B. SageMaker Pipelines
C. EventBridge Scheduler alone
D. Amazon MWAA

<details><summary>Answer</summary>

**D.** MWAA runs Apache Airflow.
A and B require redefining workflows. C only schedules invocations.
</details>

### Q3
A workflow must pause for up to several days until a reviewer responds. Which design fits?

A. Standard workflow with a task token callback
B. A Lambda function that sleeps
C. An Express workflow
D. A longer SQS visibility timeout alone

<details><summary>Answer</summary>

**A.** Standard workflows support long waits and callbacks.
B exceeds Lambda duration limits. C is short-lived. D is not orchestration.
</details>

### Q4
Retraining starts while a multi-file upload is still in progress. What is the best fix?

A. Use a larger training instance
B. Disable EventBridge
C. Trigger on a completion marker written after all files
D. Retry training until it succeeds

<details><summary>Answer</summary>

**C.** The marker signals completeness.
A does not address timing. B removes automation. D may succeed on partial data.
</details>

### Q5 (choose TWO)
A RAG application must reflect added and deleted source documents automatically.

A. Fine-tune the model nightly
B. React to S3 create and delete events
C. Raise the model temperature
D. Start a knowledge base ingestion job from the workflow
E. Increase endpoint instance count

<details><summary>Answer</summary>

**B and D.** Detect the change, then synchronize the index.
A is unnecessary and does not update retrieval. C and E are unrelated to freshness.
</details>
