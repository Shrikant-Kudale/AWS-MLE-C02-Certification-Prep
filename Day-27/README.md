# Day 27: Scaling, Purchasing Options and Token Cost

**Curriculum date:** 2026-10-27 (schedule label)
**Domain 4:** Operating, Monitoring, and Securing ML and AI Solutions (24%)
**Task 4.2:** Optimize and manage ML and AI infrastructure costs and performance

## Architecture guide

```text
                 ┌─ target tracking: InvocationsPerInstance ─┐
Traffic ─> SageMaker endpoint variant <──── Application Auto Scaling
                 └─ step scaling: alarm on ConcurrentRequestsPerModel ─┘

App ─> application inference profile (tags) ─> Bedrock on-demand tiers
Bulk JSONL in S3 ─> Bedrock batch job ─> results in S3
CloudWatch token metrics ─> alarms ─> SNS      Cost Explorer / Budgets / CUR by tag
```

## Endpoint auto scaling

1. Register the variant: `ServiceNamespace="sagemaker"`, `ResourceId="endpoint/<name>/variant/<variant>"`, `ScalableDimension="sagemaker:variant:DesiredInstanceCount"`, with min and max.
2. Attach a policy.

**Target tracking** keeps a metric near a target and manages its own alarms. The predefined metric `SageMakerVariantInvocationsPerInstance` is invocations per instance **per minute**. Derive the target from a load test:

`target = max sustainable RPS per instance x safety factor x 60`

For 20 RPS and a 0.5 factor, the target is 600. Scale-out cooldown is usually short and scale-in cooldown longer, to avoid flapping.

**Step scaling** adds capacity in increments that depend on how far an alarm is breached. You create the CloudWatch alarm and point it at the policy ARN. Use it for aggressive, tiered reactions to spikes. Step bounds are **offsets from the alarm threshold**.

**Scheduled scaling** changes min/max ahead of predictable peaks. **High-resolution concurrency metrics** react faster for generative AI endpoints. **Scale to zero** is available for asynchronous endpoints and inference-component based endpoints (with an extra step policy to wake from zero), not for a classic variant's instance count minimum. Serverless inference scales by concurrency without instance policies.

## SageMaker purchasing and right-sizing

| Option | Fit | Caveat |
|---|---|---|
| On-demand | Variable or new workloads | No commitment |
| **SageMaker AI Savings Plans** | Steady spend, 1 or 3 years, commit in currency per hour; flexible across eligible SageMaker usage (notebooks, processing, training, real-time and batch transform), instance families and Regions | Compute Savings Plans do **not** cover SageMaker; commitment is paid even if unused; check current eligibility |
| Managed Spot Training | Interruptible training with checkpoints | Training only, not real-time hosting |
| Multi-model / inference components | Many underused models | Contention and cold loads |
| Serverless / asynchronous | Spiky, idle or large-payload work | Cold starts or queued latency |

Use SageMaker Inference Recommender and load tests to pick instances.

## Bedrock capacity and pricing choices

| Choice | When | How |
|---|---|---|
| On-demand Standard tier | Default interactive use | Pay per token |
| Priority tier | Latency-sensitive, no commitment, premium | `serviceTier={"type": "priority"}` |
| Flex tier | Latency-tolerant, discounted | `serviceTier={"type": "flex"}` |
| Reserved tier | Predictable tokens per minute, 1 or 3 month reservation, overflow to Standard | Arranged through the AWS account team |
| Batch inference | Large offline jobs, no immediate response, discounted for supported models | JSONL in S3, `CreateModelInvocationJob` |
| Provisioned Throughput | Dedicated model units billed per hour, optional commitment; historically required to serve many custom models | `CreateProvisionedModelThroughput` |

Tier and batch support differ per model and Region. Some custom models now support on-demand deployment, so check the current documentation rather than assuming Provisioned Throughput is mandatory. Priority, Standard and Flex share on-demand quota.

## Token cost monitoring

- CloudWatch `InputTokenCount`, `OutputTokenCount`, `CacheReadInputTokenCount`, `CacheWriteInputTokenCount` by `ModelId`.
- **Application inference profiles** wrap a model with cost allocation tags so each team or application is attributable; activate tags in Billing.
- `converse` returns a `usage` block for per-request accounting.
- AWS Budgets and Cost Anomaly Detection alert on spend.
- Reduce cost: smaller model, prompt routing, shorter system prompts, trimmed RAG context, a sensible `maxTokens`, prompt caching, batch or Flex.

## Exam traps

- Do not target-track CPU when the real limit is request concurrency or GPU.
- `InvocationsPerInstance` targets are per minute, not per second.
- Setting min capacity to 1 gives no high availability; use at least 2 instances across Availability Zones for production.
- Batch inference is not for chat. Provisioned Throughput costs money while idle.
- Cost allocation tags are not retroactive.

## Enterprise use case

An insurer scales a scoring endpoint by target tracking with a scheduled morning minimum, covers the steady baseline with a Savings Plan, summarizes claim documents overnight with Bedrock batch, and charges each business unit through tagged inference profiles with token alarms.

## Lab

1. `python autoscaling.py apply --endpoint E --max-capacity 4 --target 600 --concurrency-threshold 20`
2. Load test, then `python autoscaling.py status --endpoint E`.
3. `python bedrock_cost.py profile-create --name team-a --source-arn ARN --team team-a --topic-arn ARN`
4. `python bedrock_cost.py invoke --model-id PROFILE_ARN --tier flex --prompt "Summarize auto scaling"` (use a model that supports Flex).
5. `python bedrock_cost.py batch-submit --model-id ID --role-arn ARN --prompts prompts.txt --s3-input s3://... --s3-output s3://.../`

The batch writer produces Converse-style `modelInput`; confirm your model's batch input format and the minimum record quota, which small files will fail.

**Cost and cleanup:** run `autoscaling.py remove`, delete endpoints, `bedrock_cost.py profile-delete`, `batch-stop` for running jobs, and delete S3 data. This lab deliberately does not buy Provisioned Throughput or Savings Plans.

## Practice questions

**Q1.** Load tests show one instance sustains 50 requests per second. With a safety factor of 0.6, what target value should `SageMakerVariantInvocationsPerInstance` use?

A. 30
B. 1800
C. 50
D. 3000

<details><summary>Answer</summary>

**B.** The metric is per minute: 50 x 0.6 x 60 = 1800.
A is the per-second value (50 x 0.6). C is the raw per-second capacity with no safety factor or conversion. D omits the safety factor (50 x 60).
</details>

**Q2.** A company must summarize 2 million documents by the next morning at the lowest cost, with no interactive requirement. Which option fits?

A. Priority tier
B. A large Provisioned Throughput commitment for six months
C. Bedrock batch inference
D. A SageMaker serverless endpoint calling the model one request at a time

<details><summary>Answer</summary>

**C.**
A charges a premium for latency that is not needed. B commits to capacity far beyond a one-off job. D adds a layer and does not discount model usage.
</details>

**Q3.** A team has steady SageMaker spend across training and hosting and expects to change instance families. Which purchase fits?

A. SageMaker AI Savings Plans
B. EC2 Instance Savings Plans
C. Compute Savings Plans
D. EC2 Reserved Instances

<details><summary>Answer</summary>

**A.** It applies flexibly to eligible SageMaker usage.
B and D apply to EC2 usage, not SageMaker ML instances. C covers EC2, Fargate and Lambda but not SageMaker.
</details>

**Q4.** Finance needs Bedrock token cost split by application that shares the same foundation model. What is best?

A. One CloudWatch dashboard filtered by Region
B. Application inference profiles with cost allocation tags
C. Bedrock Guardrails
D. A separate KMS key per prompt

<details><summary>Answer</summary>

**B.**
A cannot attribute shared-model usage to applications. C is for safety. D is not a billing attribution mechanism.
</details>

**Q5.** Traffic can jump tenfold within a minute. The team wants to add 1 instance for a small breach and 4 for a large breach. Which policy meets this?

A. Target tracking with a longer scale-out cooldown
B. A SageMaker Savings Plan
C. Scheduled scaling once a day
D. Step scaling attached to a CloudWatch alarm

<details><summary>Answer</summary>

**D.**
A does not express tiered adjustments and a longer cooldown slows it. B is billing only. C cannot react to unpredictable spikes.
</details>
