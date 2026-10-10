# Day 10 - Foundation Model Selection on Amazon Bedrock and the Converse API

**Curriculum date:** 2026-10-10 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.1:** Choose a modeling approach

## Objectives

- Select among Claude, Amazon Nova, Meta Llama and Amazon Titan by latency, context window, modality, customization and cost.
- Call any supported model through one request shape with `Converse` and `ConverseStream`.
- Measure candidates on your own prompts before committing.

## Architecture guide

```mermaid
flowchart LR
    App --> G[Guardrail optional]
    G --> C[bedrock-runtime Converse / ConverseStream]
    C --> P{modelId}
    P --> F[Foundation model ID]
    P --> IP[Inference profile: geo or global]
    P --> CM[Custom model deployment or provisioned ARN]
    P --> PR[Managed prompt ARN / prompt router]
    C --> CW[CloudWatch tokens and latency]
    C --> L[Model invocation logging to S3 or CloudWatch Logs]
```

Selection funnel: hard constraints (region, data residency, modality, context, tool use) -> quality evaluation on your data -> latency -> cost per successful task.

## Model family comparison

Model line-ups, limits and lifecycle states change often and differ by region. Treat this table as a starting hypothesis and confirm each model card.

| Family | Typical strengths | Modalities (varies by model) | Watch for |
|---|---|---|---|
| Anthropic Claude | Complex reasoning, coding, long documents, tool use; tiers trade speed for depth (Haiku, Sonnet, Opus) | Text, image, document input; text output | Higher per-token cost on larger tiers; older versions retire (Claude 3 Haiku has reached or been scheduled for end of life) |
| Amazon Nova | Price-performance, several sizes; Nova 2 Lite documents a 1M-token context with text, image and video input | Text, image, video input; separate media and speech models | Check region and inference-profile requirements; Nova 2 Lite is reached through geo or global profiles |
| Meta Llama | Open weights, portable to SageMaker AI or Custom Model Import | Text; some versions add image input | Features such as tool use or system prompts differ by version |
| Amazon Titan | Today mainly embeddings and image models | Text/image embeddings, image generation | Do not assume Titan Text generation models are still available; check the lifecycle page |

## Requirement-driven decision table

| Requirement | Choose | Reason |
|---|---|---|
| Sub-second interactive classification | Small tier model, streaming, short `maxTokens` | Time to first token and total tokens dominate |
| Analyze a very large contract set in one call | Long-context model, or RAG if the corpus exceeds it | Context is a hard limit; stuffing it costs input tokens on every call |
| Video or image understanding | A model whose card lists that input modality | Modality is a hard filter |
| Large nightly backlog, no latency need | Batch inference, or Flex tier where supported | Lower unit price for delay tolerance |
| Strict latency target at peak | Priority or Reserved tier, or provisioned capacity | Better capacity assurance |
| Repeated large system prompt | Prompt caching (`cachePoint`) where supported | Cached input tokens are cheaper and faster |
| Mixed easy and hard prompts | Intelligent prompt routing or an app-level cascade | Send only hard cases to the larger model |
| Higher throughput across regions | Cross-region inference profile | Routes within a geography, or globally |

## Converse API essentials

Request: `modelId`, `messages` (role plus content blocks), `system`, `inferenceConfig` (`maxTokens`, `temperature`, `topP`, `stopSequences`), `toolConfig`, `guardrailConfig`, `additionalModelRequestFields` for model-specific options, `promptVariables` for managed prompts, `performanceConfig`, `requestMetadata`.

Content blocks include `text`, `image`, `document`, `video`, `toolUse`, `toolResult`, `guardContent` and `cachePoint`.

Response: `output.message`, `stopReason` (`end_turn`, `tool_use`, `max_tokens`, `stop_sequence`, `guardrail_intervened`, `content_filtered`), `usage` (`inputTokens`, `outputTokens`, `totalTokens`) and `metrics.latencyMs`.

| API | Use | Portability |
|---|---|---|
| `Converse` / `ConverseStream` | Chat and tool use across models | One schema |
| `InvokeModel` / `InvokeModelWithResponseStream` | Embeddings, image generation, provider-native features, imported models | Provider-specific body |
| `CreateModelInvocationJob` | Batch inference from S3 | Asynchronous |

Authentication: IAM (SigV4) is preferred for workloads. Amazon Bedrock API keys (`AWS_BEARER_TOKEN_BEDROCK`) simplify exploration; use short-term keys and restrict long-term ones. IAM must allow `bedrock:InvokeModel` (which authorizes Converse) and `bedrock:InvokeModelWithResponseStream` on the model and, for profiles, the profile and underlying model ARNs.

## Cost reasoning

Cost per request = input tokens x input price + output tokens x output price (plus cache read/write rates). Compare cost per **successful** task: a cheaper model that needs retries or a longer prompt may cost more. This repo never hardcodes prices; pass current ones from the Bedrock pricing page.

## Exam traps

1. Converse does not make unsupported features appear. A model without image input still rejects images.
2. `max_tokens` as stop reason means truncated output, not a model failure.
3. Lowering `temperature` increases determinism; it does not add knowledge. Use RAG for missing facts.
4. A cross-region profile can route outside the source region; check residency rules before choosing global.
5. `ThrottlingException` calls for backoff, profiles, quota increases or reserved capacity, not a bigger prompt.
6. Embedding models are called with `InvokeModel`, not `Converse`.

## Enterprise use case

An insurer triages claims. A small Nova model classifies and routes submissions, a Claude model handles disputed multi-document cases, and nightly summarization runs as batch inference. Guardrails mask PII, invocation logging goes to an encrypted bucket, and application inference profiles tag token spend by business unit.

## Lab

File: `compare_models.py`.

1. Enable access to candidate models and note their IDs or inference profile IDs.
2. Create `prompts.jsonl` with lines such as `{"id":"1","prompt":"Classify this claim: ...","expected_substring":"water damage"}`.
3. Create `prices.json` mapping each model ID to `{"input_per_1k": <value>, "output_per_1k": <value>}` from the pricing page.
4. Run:

```bash
python compare_models.py --region <region> --model-id <ID_A> --model-id <ID_B> \
  --prompts prompts.jsonl --prices prices.json --stream
```

5. Compare pass rate, p50/p95 latency, time to first token and cost per passed prompt.

## Cost and cleanup

Every call bills tokens. Start with a handful of prompts and a small `--max-tokens`. The script creates no resources; delete any invocation logs and API keys you created for the lab.

## Scenario questions

### Q1
A team wants to swap between three chat models without rewriting request parsing code. Which approach fits?

- A. `InvokeModel` with a separate body builder per provider
- B. The Converse API with the model ID supplied as configuration
- C. A SageMaker batch transform job
- D. `CreateModelCustomizationJob`

<details><summary>Answer</summary>

**Correct: B.** Converse gives a consistent message schema, so changing the model is mostly a configuration change.
- A is wrong: it keeps provider-specific code, which the team wants to remove.
- C is wrong: batch transform is offline SageMaker inference.
- D is wrong: customization trains a model and does not solve request portability.
</details>

### Q2
An application sends the same 15,000-token policy manual with every question to a model that supports prompt caching. Latency and input cost are high. What is the most direct improvement?

- A. Raise `temperature`
- B. Increase `maxTokens`
- C. Place a cache checkpoint after the static manual content
- D. Switch from `Converse` to `InvokeModel`

<details><summary>Answer</summary>

**Correct: C.** Caching the static prefix avoids reprocessing it on each request, within the model's cache limits and TTL. Verify the model's maximum cacheable size.
- A is wrong: temperature affects sampling only.
- B is wrong: it allows longer output and can raise cost.
- D is wrong: the API choice does not remove repeated input processing.
</details>

### Q3
A job must summarize two million support tickets by tomorrow morning at the lowest cost. No user waits for results. Which option is best?

- A. Bedrock batch inference reading from and writing to S3
- B. Synchronous `Converse` calls from one thread
- C. Provisioned capacity with a long commitment
- D. A real-time SageMaker endpoint running continuously

<details><summary>Answer</summary>

**Correct: A.** Batch inference targets large asynchronous workloads at a discounted rate (confirm model and region support).
- B is wrong: it is slow, throttle-prone and priced at on-demand rates.
- C is wrong: a long commitment for a one-night job wastes money.
- D is wrong: an always-on endpoint adds hosting work and idle cost.
</details>

### Q4
A European healthcare app must keep inference processing inside the EU while absorbing traffic bursts. Which choice fits?

- A. A global cross-region inference profile
- B. A single us-east-1 model ID
- C. Disable throttling in the SDK
- D. An EU geographic inference profile, after confirming the model supports it

<details><summary>Answer</summary>

**Correct: D.** A geographic profile spreads load across regions within that geography.
- A is wrong: global routing may process requests outside the EU.
- B is wrong: it moves processing to the US.
- C is wrong: service quotas are enforced server-side; client settings cannot disable them.
</details>

### Q5 (Select TWO)
Responses are frequently cut off mid-sentence and the first words appear slowly in a chat UI. Which two changes address these symptoms?

- A. Lower `topP` to 0
- B. Check `stopReason` and raise `maxTokens` when it is `max_tokens`
- C. Add more few-shot examples to every prompt
- D. Move the model call to a Glue job
- E. Use `ConverseStream` to render tokens as they arrive

<details><summary>Answer</summary>

**Correct: B and E.** The stop reason confirms truncation, and streaming reduces perceived latency.
- A is wrong: sampling settings do not control length limits.
- C is wrong: longer prompts increase processing time.
- D is wrong: a Glue job is a data integration batch tool, not a chat path.
</details>
