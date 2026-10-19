# Day 19: Inference Optimization, LLM Serving and Bedrock Capacity Options

**Curriculum date:** 2026-10-19 (schedule label)
**Domain:** 3 - Deployment and orchestration | **Task:** 3.1 Select deployment infrastructure

## Architecture guide

```mermaid
flowchart LR
    W[Model weights] --> Q{Who runs the servers?}
    Q -- You, on SageMaker AI --> C[LMI / vLLM / TensorRT-LLM / Triton container] --> G[GPU or AWS AI chip endpoint]
    Q -- Bedrock, your open-weight model --> I[Custom Model Import] --> R[InvokeModel on imported ARN]
    Q -- Bedrock, catalog model --> P[Inference profile] --> D[Destination Regions]
```

### Precision
- **FP32 to FP16/BF16:** roughly halves weight memory, usually with negligible quality change on GPUs. BF16 keeps a wider exponent range than FP16.
- **INT8:** about a quarter of FP32 size. Needs calibration (static) or computes activation scales at run time (dynamic). Always re-evaluate quality on your own test set.
- **FP8, 4-bit AWQ/GPTQ:** common LLM options; support depends on the GPU generation and engine.

Rough weight memory is parameters times bytes per parameter: a 7-billion-parameter model is about 14 GB in FP16 and 7 GB in 8-bit. The KV cache, activations and runtime need additional memory, and the cache grows with context length and concurrency.

*Model size reduction as a standalone skill is de-emphasized in C02; know it as a cost and latency lever.*

### Serving engines
- **vLLM:** paged KV cache, continuous batching, wide model support.
- **TensorRT-LLM / TensorRT:** compiles optimized NVIDIA engines; high performance but tied to GPU type, version and shapes.
- **LMI (Large Model Inference) containers:** AWS deep learning containers based on DJL Serving, configured with environment variables such as `HF_MODEL_ID`, `OPTION_TENSOR_PARALLEL_DEGREE`, `OPTION_QUANTIZE` and `OPTION_MAX_MODEL_LEN`. Available engines and variables differ by container version, including TensorRT-LLM support, so read the release notes for the image you pin.
- **Triton:** multi-framework server for classic deep learning, with dynamic batching.

*SageMaker Neo compilation for edge devices is de-emphasized in C02.* AWS Neuron compilation for Inferentia and Trainium remains a way to target AWS AI chips.

### Bedrock cross-Region inference
A **system-defined inference profile** routes requests from a source Region to several destination Regions for more throughput. **Geographic** profiles (for example `us.` or `eu.` prefixes) stay within a geography. **Global** profiles can use commercial Regions worldwide. IAM and service control policies must permit the model in every destination; one blocked destination can cause failures. Confirm destinations with `GetInferenceProfile` rather than trusting the prefix. An **application inference profile** is your own tagged resource for cost allocation. Supported models change often.

### Custom Model Import
Import Hugging Face format weights (`safetensors`, config, tokenizer files) of supported architectures such as Llama, Mistral, Mixtral, Qwen and GPT-OSS variants, then call `InvokeModel` on demand. As documented at the time of writing: limited Regions; text models under 200 GB and multimodal under 100 GB; no embedding models; no batch inference and no CloudFormation support. Check the current documentation.

## Decision table

| Need | SageMaker AI + LMI | Custom Model Import | Bedrock catalog + inference profile |
|---|---|---|---|
| Control instance, engine, quantization | Full | None | None |
| Serve your fine-tuned open weights | Yes | Yes, supported architectures | No (separate customization features) |
| No servers to manage | No | Yes | Yes |
| Absorb bursts across Regions | You design it | No cross-Region profile assumed | Yes |
| Unsupported or novel architecture | Yes | No | No |

## Exam traps

1. Quantization reduces memory and often latency, but not guaranteed accuracy.
2. Inference profiles improve throughput; they are not a data-residency control unless the geography matches the requirement.
3. Cross-Region inference does not require you to deploy the model in each Region.
4. Out-of-memory under load with a model that loads fine usually means KV cache: reduce context length or concurrency, quantize or add GPUs.
5. TensorRT engines are hardware-specific; rebuild after changing GPU family.
6. Tensor parallelism splits one model across GPUs; adding instances replicates it.

## Enterprise use case

A European bank uses an EU geographic profile for its summarization assistant, with an application profile per department. Its fine-tuned Llama-family classifier runs through Custom Model Import for bursty use, while a latency-critical model runs on SageMaker AI with LMI and an FP8 checkpoint after passing an offline quality gate.

## Lab

1. `python deploy_lmi.py deploy --region R --role-arn ARN --image-uri LMI_URI --model-id ID --precision fp16`, then `invoke --prompt "..."`. Repeat under another `--name` with a quantized setting and compare quality, latency and memory.
2. `python bedrock_profiles_and_import.py list-profiles --region R`, then `show-profile` and `converse` with a profile ID.
3. Optionally run `import-model`, then `invoke-imported --body-file request.json`.
4. Clean up: `deploy_lmi.py cleanup`, `delete-profile`, `delete-model`.

**Cost warning:** GPU endpoints bill hourly; imported models bill while active and for storage. Quantized variants require compatible hardware.

## Practice questions

### Q1
An application in `us-east-1` is throttled during peaks when invoking a Bedrock model. Data may be processed anywhere in the US. What is the simplest improvement?

A. Deploy the model on a SageMaker AI endpoint in each Region
B. Import the catalog model with Custom Model Import
C. Invoke through the US geographic cross-Region inference profile
D. Increase the client's `maxTokens`

<details><summary>Answer</summary>

**C.** The profile distributes requests across US Regions.
- A: much more operational work and often impossible for proprietary models.
- B: imports your own supported weights, not catalog models.
- D: raises token consumption and can worsen throttling.
</details>

### Q2
Calls through a cross-Region profile fail intermittently with access denied. An SCP allows only the source Region. Why?

A. Some requests route to destination Regions that the SCP blocks
B. Profiles require provisioned throughput
C. The model must be fine-tuned first
D. Converse does not accept profile IDs

<details><summary>Answer</summary>

**A.** Every destination must be permitted.
- B: system profiles are used on demand.
- C: no such requirement.
- D: Converse accepts a profile ID or ARN.
</details>

### Q3
A 13-billion-parameter model must fit on a single GPU with 24 GB, and slight accuracy loss is acceptable after validation. Which is best?

A. Serve FP32 weights
B. Use 8-bit or lower quantization supported by the engine
C. Add a second endpoint instance
D. Use serverless inference

<details><summary>Answer</summary>

**B.** About 13 GB in 8-bit leaves room for cache; FP16 would need about 26 GB.
- A: about 52 GB.
- C: replicates the model; each copy still must fit.
- D: no GPU.
</details>

### Q4
A team has fine-tuned weights of a supported architecture in S3 and wants on-demand inference with no infrastructure. Which service feature?

A. SageMaker multi-model endpoint
B. Application inference profile
C. Batch transform
D. Bedrock Custom Model Import

<details><summary>Answer</summary>

**D.** It hosts imported weights behind the Bedrock runtime.
- A: you manage instances.
- B: wraps existing models for tracking; it cannot upload weights.
- C: offline SageMaker AI jobs.
</details>

### Q5
Finance wants Bedrock costs attributed to each of three applications using the same model. Which approach?

A. A separate AWS Region per application
B. A global system profile shared by all
C. A tagged application inference profile per application
D. Different temperature settings

<details><summary>Answer</summary>

**C.** Tags on application profiles flow into cost allocation once activated.
- A: Region is a poor and constrained cost dimension.
- B: one shared profile cannot separate usage.
- D: unrelated to billing attribution.
</details>
