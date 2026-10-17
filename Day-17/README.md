# Day 17: Choosing a SageMaker AI Inference Option

**Curriculum date:** 2026-10-17 (schedule label)
**Domain:** 3 - Deployment and orchestration | **Task:** 3.1 Select deployment infrastructure

## Architecture guide

Start from the request pattern, not the model. Ask in order: Is a caller waiting? How large is each payload? How long does one prediction take? Is traffic steady, spiky or scheduled?

```mermaid
flowchart TD
    A[Need predictions] --> B{Whole dataset on a schedule?}
    B -- yes --> BT[Batch transform: S3 in, S3 out, no endpoint]
    B -- no --> C{Payload over 25 MB or processing over 60 s?}
    C -- yes --> AS[Asynchronous endpoint: S3 + internal queue + SNS]
    C -- no --> D{Intermittent traffic, tolerates cold start, CPU is enough?}
    D -- yes --> SL[Serverless endpoint]
    D -- no --> RT[Real-time endpoint + auto scaling]
```

## Decision matrix

| Criterion | Real-time | Serverless | Asynchronous | Batch transform |
|---|---|---|---|---|
| Caller experience | Synchronous | Synchronous | Queued; result in S3 | Offline job |
| Max payload | 25 MB | 4 MB | 1 GB | 100 MB per mini-batch; dataset can be many GB |
| Max processing | 60 s (8 min streaming) | 60 s | 1 hour | 1 hour per invocation; jobs can run for days |
| Idle cost | Instances always billed | No compute charge when idle (provisioned concurrency is billed) | Can scale to 0 instances | None after job ends |
| GPU | Yes | No | Yes | Yes |
| Cold start | No | Yes | Yes when scaled from 0 | Job start-up |
| Scaling signal | Invocations or concurrency per instance | `MaxConcurrency` | Queue backlog | `InstanceCount`, concurrency |

Limits change, so confirm them in the SageMaker AI documentation. Inline request bodies for `InvokeEndpointAsync` (small payloads, no S3 upload) were announced in 2026; the S3 `InputLocation` path remains the pattern the exam is likely to describe.

## Configuration anchors

- **Real-time:** `ProductionVariants` with `InstanceType`, `InitialInstanceCount`; target tracking on `SageMakerVariantInvocationsPerInstance`. `RoutingStrategy=LEAST_OUTSTANDING_REQUESTS` helps when request durations vary. Use two or more instances for multi-AZ availability.
- **Serverless:** `ServerlessConfig` with `MemorySizeInMB` (1024 to 6144 in 1 GB steps), `MaxConcurrency`, optional `ProvisionedConcurrency` (no greater than max concurrency). Serverless does not support GPUs, data capture, VPC configuration, multiple production variants or multi-model hosting.
- **Asynchronous:** `AsyncInferenceConfig` makes the endpoint async. Scale to zero needs `MinCapacity=0` **and** a step policy alarmed on `HasBacklogWithoutCapacity`; target tracking on `ApproximateBacklogSizePerInstance` handles the rest.
- **Batch transform:** `SplitType`, `BatchStrategy`, `MaxPayloadInMB`, `MaxConcurrentTransforms`. The product of the last two must not exceed 100 MB. Instances parallelize across input **objects**, so one huge file does not benefit from many instances. `DataProcessing` filters and joins IDs back to predictions.

SageMaker Model Monitor is no longer open to new customers (from 2026-07-30). Data capture itself still records requests for your own analysis.

## Exam traps

1. "Large payload, minutes of processing, near-real-time, pay nothing when idle" is asynchronous, not serverless.
2. Serverless is wrong whenever a GPU is required.
3. Batch transform creates no persistent endpoint; do not pick a scheduled real-time endpoint for a nightly scoring file.
4. Provisioned concurrency reduces cold starts but removes the "free when idle" property.
5. `SplitType=None` sends each file as one request and can exceed the payload limit.
6. Scaling an ordinary real-time production variant stops at one instance. Scale to zero on real-time endpoints requires inference components (Day 18).

## Enterprise use case

An insurer runs one fraud platform with four paths: quote scoring in the web funnel (real-time, two or more instances), an internal underwriter tool used a few times an hour (serverless), 300 MB claim-document bundles that take several minutes (asynchronous with SNS notification), and a nightly rescoring of all open policies (batch transform joined on policy ID). One model artifact can serve several paths if the container supports each contract.

## Lab

1. Provide a trained model artifact in S3, an inference image URI and an execution role.
2. `python deploy_inference_options.py model --region R --role-arn ARN --image-uri URI --model-data-url s3://B/model.tar.gz`
3. Run `realtime`, `serverless`, `async` (add `--output-s3 s3://B/out`), then `batch --input-s3 s3://B/in/ --output-s3 s3://B/out`. The batch input is CSV with an ID in column 0.
4. Compare latency of a first and second serverless request, and watch the async endpoint scale in.
5. `python deploy_inference_options.py cleanup --region R`

**Cost warning:** real-time instances bill continuously until deleted. Cleanup removes endpoints, configs, the model, scaling targets and the alarm. S3 objects and CloudWatch logs remain; delete them separately.

## Practice questions

### Q1
A model processes 400 MB video files; each prediction takes about 6 minutes. Requests arrive irregularly and the team wants no instance cost during idle hours. Which option fits?

A. Serverless inference with 6144 MB memory
B. Real-time endpoint with response streaming
C. Asynchronous inference scaling to zero
D. Real-time endpoint with a larger instance

<details><summary>Answer</summary>

**C.** Async accepts up to 1 GB, runs up to an hour, queues requests and can scale to zero.
- A: 4 MB and 60 s limits.
- B: payload limit is 25 MB, and instances remain billed.
- D: instance size does not change payload or timeout limits.
</details>

### Q2
An internal CPU model receives a few requests per hour with long gaps. Occasional start-up delay is acceptable. What minimizes cost and operations?

A. Serverless inference
B. Real-time endpoint on one small instance
C. Hourly batch transform
D. Real-time endpoint with target tracking from 2 instances

<details><summary>Answer</summary>

**A.** Serverless bills for use and needs no capacity management.
- B: pays for idle time.
- C: callers would wait up to an hour.
- D: highest idle cost of the choices.
</details>

### Q3
A nightly job scores a single 40 GB CSV. Increasing `InstanceCount` from 1 to 8 barely changes runtime. What is the best fix?

A. Set `SplitType` to `None`
B. Split the input into many S3 objects
C. Switch to serverless inference
D. Raise `MaxPayloadInMB` to 100 and keep one file

<details><summary>Answer</summary>

**B.** Batch transform distributes S3 objects among instances; multiple files let all eight work.
- A: sends the whole 40 GB as one request, which fails.
- C: wrong pattern for bulk offline scoring.
- D: changes request size, not distribution; combined with concurrency above 1 it also breaks the 100 MB product limit.
</details>

### Q4
An async endpoint has `MinCapacity=0` and a target tracking policy on backlog per instance. After scaling in, new requests sometimes wait far too long before any instance starts. What should be added?

A. Provisioned concurrency
B. A second production variant
C. Data capture
D. A step scaling policy triggered by a `HasBacklogWithoutCapacity` alarm

<details><summary>Answer</summary>

**D.** It scales from zero as soon as work is queued, without waiting for the per-instance backlog target to be exceeded.
- A: a serverless setting.
- B: does not address scaling from zero.
- C: records payloads only.
</details>

### Q5
A mobile app needs responses within 150 ms, 24 hours a day, using a GPU model with 100 KB payloads. Select **TWO** appropriate actions.

A. Deploy a real-time endpoint on GPU instances across at least two instances
B. Use serverless inference with maximum memory
C. Configure target tracking auto scaling based on a load-tested metric
D. Use asynchronous inference with SNS notifications
E. Run batch transform every minute

<details><summary>Answer</summary>

**A and C.** Persistent GPU capacity meets latency and availability; load-tested scaling handles demand.
- B: no GPU and possible cold starts.
- D: queued processing does not guarantee interactive latency.
- E: job start-up alone exceeds the latency budget.
</details>
