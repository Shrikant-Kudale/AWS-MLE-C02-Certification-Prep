# Day 26: Operational Observability and Runbooks

**Curriculum date:** 2026-10-26 (schedule label)
**Domain 4:** Operating, Monitoring, and Securing ML and AI Solutions (24%)
**Task 4.1:** Monitor model inference (operational health of ML and generative AI workloads; also supports Task 4.2)

## Architecture guide

```text
Client ──> SageMaker Runtime ──> [overhead] ──> model container
  │             │                                  │
  │             ├─ AWS/SageMaker: Invocations, 4XX, 5XX, ModelLatency, OverheadLatency
  │             ├─ /aws/sagemaker/Endpoints: CPU, Memory, Disk, GPU utilization
  │             └─ CloudWatch Logs: /aws/sagemaker/Endpoints/<endpoint>
  │
  ├──> bedrock-runtime ── AWS/Bedrock metrics + model invocation logs (CWL / S3)
  ├──> AgentCore ── OpenTelemetry (ADOT) spans, metrics, logs ──> CloudWatch GenAI Observability
  └──> X-Ray / OpenTelemetry traces (client, API Gateway, Lambda)
        CloudWatch alarms ──> composite alarm ──> SNS ──> on-call runbook
        AWS CloudTrail: who called which API
```

### SageMaker endpoint metrics

| Metric | Meaning | Notes |
|---|---|---|
| `ModelLatency` | Time the container takes, including local communication with it | **Microseconds** |
| `OverheadLatency` | SageMaker time to respond minus `ModelLatency` | Microseconds; affected by payload size, auth, request rate, serverless cold start effects |
| `Invocation4XXErrors` | Requests where the model returned 4xx | Bad payload, wrong content type, too large |
| `Invocation5XXErrors` | Requests where the model returned 5xx | Container crash, timeout, memory exhaustion |
| `InvocationModelErrors` | Any non-2xx result, including socket errors and timeouts | Broader than the two above |
| `InvocationsPerInstance` | Load normalized by instance count | Use `Sum`; the scaling signal |
| `ConcurrentRequestsPerModel` | In-flight requests | Good for long-running generation |
| `ModelSetupTime` | Serverless compute launch time | Cold starts |

Client-observed latency is network + overhead + model latency. Alarm on percentiles (`p99`), not averages. Dimensions are `EndpointName` and `VariantName`. Detailed per-instance dimensions require enhanced metrics.

### X-Ray and tracing

X-Ray shows where time goes across services (API Gateway, Lambda, SDK calls). A SageMaker endpoint does not automatically give you spans from inside your model code; instrument the caller, and the container if you need it. AWS placed the **X-Ray SDKs and daemon in maintenance mode on February 25, 2026** and recommends **OpenTelemetry** (for example the AWS Distro for OpenTelemetry) for new instrumentation. X-Ray as a trace backend continues.

### Bedrock

- **Metrics** (`AWS/Bedrock`, dimension `ModelId`): `Invocations`, `InvocationLatency`, `InvocationClientErrors`, `InvocationServerErrors`, `InvocationThrottles`, `InputTokenCount`, `OutputTokenCount`, `TimeToFirstToken`, `EstimatedTPMQuotaUsage`, cache read/write token counts. Requests failing before the model is resolved lack the `ModelId` dimension.
- **Model invocation logging** is **off by default**, configured per account and Region with `PutModelInvocationLoggingConfiguration`. It delivers request metadata and, when enabled, prompt and response bodies to CloudWatch Logs and/or S3; large bodies go to S3. Treat these logs as sensitive data: encrypt, restrict and expire them. Coverage varies by API and endpoint, so check the current documentation.
- **CloudTrail** records API activity; it is not a prompt log.

### AgentCore Observability

Enable **CloudWatch Transaction Search** once per account and Region. Add `aws-opentelemetry-distro` and start the agent with `opentelemetry-instrument`. Runtime provides service metrics and log groups; memory and gateway need log and trace delivery configured. Traces show sessions, model calls, tool calls, latency and errors. Where spans are stored depends on Region and settings, so check the current guide.

## Service comparison

| Question | Tool |
|---|---|
| Is the endpoint slow or failing? | CloudWatch metrics and alarms |
| Why did the container fail? | CloudWatch Logs |
| Which hop is slow? | X-Ray / OpenTelemetry traces |
| What prompt produced this answer? | Bedrock invocation logging |
| Which tool did the agent call, and in what order? | AgentCore Observability |
| Who changed the endpoint? | CloudTrail |
| Has the data drifted? | Drift monitoring (Day 25), not operational metrics |

## Runbooks

### Out of memory (OOM)

1. Symptoms: 5xx spikes, failed health checks, `MemoryUtilization` or `GPUMemoryUtilization` climbing, log messages such as `CUDA out of memory` or a killed worker.
2. Contain: shift traffic to the previous variant or roll back the endpoint config.
3. Diagnose: correlate with payload size, batch size, concurrency, model count (multi-model endpoints), or a new model version.
4. Fix: lower server workers, batch size, sequence length or concurrency; use a larger memory or GPU instance; quantize if quality allows. Scaling out helps only when memory grows with per-instance load, not when one model does not fit.
5. Training OOM is different: reduce batch size, use gradient accumulation or distributed model parallelism, or larger instances.

### Throttling

1. Identify the source: `ThrottlingException` (HTTP 429) from Bedrock, SageMaker API rate limits, or serverless endpoint concurrency limits.
2. Retry with exponential backoff and jitter (`botocore` `retries={"mode": "adaptive"}`), and cap attempts to avoid retry storms.
3. Bedrock: check token and request quotas; note that large `maxTokens` values reserve quota. Request increases, use cross-Region inference profiles, smooth bursts with SQS, or move to a higher service tier or reserved capacity.
4. SageMaker: scale out, raise serverless `MaxConcurrency`, or use asynchronous inference for bursts.

### Latency breach

High `ModelLatency`: profile the model, check utilization, scale or change instance. High `OverheadLatency` with normal `ModelLatency`: check payload size, serverless cold starts, and client connection reuse.

## Exam traps

- Latency metrics are microseconds: a 500 ms threshold is `500000`. Bedrock latency is milliseconds.
- `Invocation4XXErrors` points to the request; retrying unchanged will not help.
- CPU and memory metrics are in `/aws/sagemaker/Endpoints`, not `AWS/SageMaker`. Multi-core CPU can exceed 100%.
- Invocation logging must be enabled; it is not retroactive.
- Missing data on an idle endpoint is normal; set `TreatMissingData`.

## Enterprise use case

A bank's assistant combines a SageMaker intent classifier with a Bedrock generator inside an agent. A composite alarm pages only when p99 latency or error rate breaches; invocation logs go to a KMS-encrypted bucket with restricted access; traces link each user session to its tool calls.

## Lab

1. `aws cloudformation deploy --template-file monitoring.yaml --stack-name day26-alarms --parameter-overrides EndpointName=NAME ModelId=MODEL_ID AlarmEmail=you@example.com`
2. Confirm the SNS subscription.
3. `python bedrock_logging.py enable --bucket B --log-group /lab/bedrock --role-arn ARN --kms-key-arn ARN` (the role must trust `bedrock.amazonaws.com` and allow `logs:CreateLogStream` and `logs:PutLogEvents`; the bucket needs a policy allowing Bedrock to write).
4. Invoke a model, then run `python bedrock_logging.py query --log-group /lab/bedrock`.

**Cost and cleanup:** alarms, log ingestion, storage and trace spans are billable. `bedrock_logging.py disable` removes the account-wide Region setting (check that no one else relies on it; the script refuses to overwrite an existing one unless `--force`). Delete the stack, log group and objects.

## Practice questions

**Q1.** Clients report 900 ms latency. `ModelLatency` p99 is 80,000 and `OverheadLatency` p99 is 750,000. What is true?

A. The model takes 80 seconds
B. Most time is spent outside the container's inference work; investigate payload size, cold starts and overhead
C. The model container is the bottleneck and needs a bigger GPU
D. The metrics show a drift problem

<details><summary>Answer</summary>

**B.** Values are microseconds: 80 ms model and 750 ms overhead.
A misreads the unit. C is wrong: model time is small. D is wrong: latency metrics do not measure drift.
</details>

**Q2.** Compliance requires retaining full prompts and responses for Bedrock calls. What should be done?

A. Enable CloudTrail data events only
B. Read the `InputTokenCount` metric
C. Enable Bedrock model invocation logging to S3 and/or CloudWatch Logs with encryption and access control
D. Turn on SageMaker data capture

<details><summary>Answer</summary>

**C.**
A is wrong: CloudTrail records API activity, not a complete content log. B is wrong: it is only a count. D is wrong: data capture applies to SageMaker endpoints.
</details>

**Q3.** An endpoint returns intermittent 5xx errors after a larger model version is deployed, and logs show `CUDA out of memory`. What is the best immediate action?

A. Roll back to the previous endpoint configuration, then resize the instance or reduce concurrency
B. Have clients retry without limit
C. Increase the CloudWatch alarm threshold
D. Enable X-Ray sampling

<details><summary>Answer</summary>

**A.** It restores service and addresses memory capacity.
B amplifies load. C hides the problem. D adds visibility but fixes nothing.
</details>

**Q4.** A team needs to see which tools an AgentCore-hosted agent invoked in a session and the latency of each. Which setup fits?

A. VPC Flow Logs
B. Cost Explorer
C. SageMaker Model Monitor
D. CloudWatch Transaction Search with OpenTelemetry (ADOT) instrumentation and AgentCore Observability

<details><summary>Answer</summary>

**D.**
A shows network flows only. B shows spend. C monitors SageMaker model data and quality, not agent traces.
</details>

**Q5.** A batch client receives Bedrock `ThrottlingException` during bursts. Which combination is most appropriate?

A. Immediate tight-loop retries and larger `maxTokens`
B. Backoff with jitter, queue-based smoothing, quota review and cross-Region inference where permitted
C. Add SageMaker instances
D. Disable invocation logging

<details><summary>Answer</summary>

**B.**
A worsens throttling and reserves more token quota. C does not change Bedrock quotas. D is unrelated to throttling.
</details>
