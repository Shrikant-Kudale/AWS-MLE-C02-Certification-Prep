# Day 18: Multi-Model Endpoints, Multi-Container Endpoints and Inference Components

**Curriculum date:** 2026-10-18 (schedule label)
**Domain:** 3 - Deployment and orchestration | **Task:** 3.1 Select deployment infrastructure

## Architecture guide

All three patterns put several models behind one endpoint to raise utilization. They differ in what is shared and who controls placement.

```
Multi-model (MME)           Multi-container (MCE)          Inference components (IC)
InvokeEndpoint              InvokeEndpoint                 InvokeEndpoint
 TargetModel=x.tar.gz        TargetContainerHostname=c2     InferenceComponentName=llm-a
      |                            |                              |
 one shared container        c1 | c2 | c3 (up to 15)        IC-A: 1 GPU x 2 copies
 loads from S3 prefix        different images,              IC-B: 2 GPU x 0..4 copies
 on demand, evicts           all resident                   scheduler places copies
 least-used models           (Direct or Serial)             managed instance scaling
```

### Multi-model endpoint
The model entry uses `Mode: MultiModel` and `ModelDataUrl` pointing to an S3 **prefix**. Upload a new archive and it is immediately invocable. The first call to an unloaded model pays download and load latency. When memory or disk is tight, SageMaker AI unloads less-used models. Watch `ModelCacheHit`, `ModelLoadingWaitTime` and `LoadedModelCount`. All models must work with one container and framework. GPU MMEs are supported only on certain instance types and model servers (for example NVIDIA Triton); check the supported list.

### Multi-container endpoint
Up to 15 containers. With `InferenceExecutionConfig.Mode=Direct`, the caller selects one by hostname, so different frameworks can coexist. With `Serial` (the default), containers form an **inference pipeline**: preprocessing, model, postprocessing, in order, per request.

### Inference components
The endpoint configuration supplies instances and an execution role but no model. Each inference component declares a model, container, `ComputeResourceRequirements` (accelerators or CPU cores, memory) and `CopyCount`. Components scale independently with Application Auto Scaling; the endpoint adds or removes instances through `ManagedInstanceScaling`. With both at a minimum of zero, the endpoint can scale to zero. Waking takes minutes and requests fail meanwhile, triggered by a step policy on `NoCapacityInvocationFailures`. **LoRA adapter components** reference a base component through `BaseInferenceComponentName`, sharing base weights.

## Decision table

| Need | MME | MCE Direct | Serial pipeline | Inference components |
|---|---|---|---|---|
| Thousands of similar small models | Best | No (15 limit) | No | Impractical |
| Different frameworks together | No | Yes | Yes (chained) | Yes |
| Chain pre/post-processing | No | No | Best | No |
| Reserve GPUs per model | No | No | No | Best |
| Scale each model separately | No | No | No | Yes |
| Predictable latency per model | Cold loads | Consistent | Sum of stages | Consistent while copies exist |
| Scale to zero | No | No | No | Yes |

## Exam traps

1. "Thousands of per-customer XGBoost models, many rarely used" points to MME.
2. "Three different frameworks, call each individually, low traffic" points to MCE Direct.
3. MCE is not an MME: containers are fixed at model creation; adding one requires a new model and endpoint configuration.
4. `TargetModel` is a path relative to the S3 prefix, not a full S3 URI.
5. Overwriting an archive under the same key in an MME can leave the cached old version serving. Use versioned file names.
6. Inference components need enough accelerators across the fleet; copies cannot be placed if requirements exceed what an instance offers.
7. Models sharing an endpoint share a failure and noisy-neighbor boundary. Strict tenant isolation may require separate endpoints and IAM conditions such as `sagemaker:TargetModel`.

## Enterprise use case

A retail SaaS vendor has 4,000 store-level forecasting models (MME, versioned keys, IAM restricting each tenant's target model). Its product-photo service runs a PyTorch detector and a scikit-learn classifier on one MCE. Its assistant hosts two open-weight LLMs and per-brand LoRA adapters as inference components on shared GPU instances, with an experimental model scaled to zero overnight.

## Lab

1. Package one or more model archives; choose images that support the pattern.
2. MME: `python shared_hosting.py deploy --pattern mme --region R --role-arn ARN --image-uri IMG --model-data-url s3://B/mme/`, then `invoke --target store1.tar.gz --payload "1,2,3"`.
3. MCE: repeat `--image-uri` and `--model-data-url` once per container; invoke with `--target container2`.
4. IC: use `--pattern ic`; for GPUs add `--instance-type` with a GPU type and `--accelerators 1`. Invoke with `--target day18-ic-1`.
5. Observe CloudWatch metrics, then run `cleanup --pattern <mme|mce|ic>` for each.

**Cost warning:** instances bill while the endpoint has capacity, and GPU instances are expensive. Cleanup deletes components first, because an endpoint with components cannot be deleted. S3 artifacts remain.

## Practice questions

### Q1
A company serves 2,500 XGBoost models with identical dependencies. Most receive few requests. What is most cost-effective?

A. One endpoint per model with serverless provisioned concurrency
B. Multi-model endpoint
C. Multi-container endpoint
D. Serial inference pipeline

<details><summary>Answer</summary>

**B.** One shared container loads models on demand from S3.
- A: thousands of endpoints to operate, plus provisioned concurrency charges.
- C: limited to 15 containers.
- D: runs containers in sequence rather than selecting one model.
</details>

### Q2
Each request must be tokenized by a custom container, scored by a framework container and formatted by a third, in that order. Which configuration?

A. MME with `ModelCacheSetting` disabled
B. MCE with Direct mode
C. Model with multiple containers in Serial mode
D. Three inference components

<details><summary>Answer</summary>

**C.** A serial inference pipeline passes each container's output to the next.
- A: model caching does not chain processing.
- B: Direct invokes only the named container.
- D: components are invoked independently; the client would orchestrate.
</details>

### Q3
Two LLMs share GPU instances. One needs 1 accelerator and steady capacity; the other needs 2 and is idle at night. Each must scale independently. Which approach?

A. Inference components with separate compute requirements and scaling policies
B. Multi-model endpoint with both archives
C. Multi-container endpoint in Direct mode
D. Two production variants with equal weights

<details><summary>Answer</summary>

**A.** Components reserve accelerators and scale copies independently, including to zero.
- B: no per-model resource reservation or scaling.
- C: containers scale together with the instance.
- D: variants split traffic between model versions on separate fleets; they do not pack models onto shared GPUs.
</details>

### Q4
Users report that the first request for an infrequently used MME model is slow, while later ones are fast. What explains this?

A. Serverless cold start
B. Auto scaling cooldown
C. Data capture overhead
D. The model is downloaded and loaded on demand

<details><summary>Answer</summary>

**D.** `ModelLoadingWaitTime` and `ModelCacheHit` would confirm it.
- A: MMEs run on provisioned instances.
- B: cooldown delays scaling, not one model's first load.
- C: would affect every captured request similarly.
</details>

### Q5
An inference component endpoint must cost nothing overnight and recover automatically. Select **TWO**.

A. Set `ManagedInstanceScaling.MinInstanceCount` to 0 and the component scalable target minimum to 0
B. Set `MaxConcurrency` to 0
C. Add a step scaling policy alarmed on `NoCapacityInvocationFailures`
D. Disable the endpoint's data capture
E. Switch the container to Serial mode

<details><summary>Answer</summary>

**A and C.** A allows copies and instances to reach zero; C adds a copy when requests arrive. Clients must retry during provisioning.
- B: a serverless setting that does not apply.
- D: unrelated to capacity.
- E: pipeline execution does not control scaling.
</details>
