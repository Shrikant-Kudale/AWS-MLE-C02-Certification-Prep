# Day 15 - Fine-Tuning, PEFT, Distillation and Custom Model Inference

**Curriculum date:** 2026-10-15 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.2:** Train, fine-tune and customize models

## Objectives

- Choose among prompting, RAG, PEFT (LoRA, QLoRA), full fine-tuning, continued pre-training and distillation.
- Use Bedrock customization and SageMaker JumpStart.
- Choose an inference path for the resulting model.

## Architecture guide

```mermaid
flowchart TD
  D[(Curated data in S3)] --> B[Bedrock customization job]
  D --> S[SageMaker AI: JumpStart, PEFT script, serverless customization, HyperPod]
  B --> CM[Bedrock custom model]
  CM --> OD[On-demand custom model deployment]
  CM --> PT[Provisioned Throughput]
  S --> W[(Weights or adapters in S3)]
  W --> CMI[Bedrock Custom Model Import]
  W --> EP[SageMaker endpoint / inference components]
```

## Customization decision table

| Problem | Technique | Data | Why |
|---|---|---|---|
| Output format slightly wrong | Prompt engineering | None or a few examples | Cheapest first step |
| Needs current private facts | RAG | Documents | Update data without training |
| Consistent task behavior or tone | Supervised fine-tuning | Labeled prompt/response pairs | Changes behavior |
| Same, with limited GPU memory | LoRA or QLoRA | Same | Trains small adapters |
| Domain vocabulary, much unlabeled text | Continued pre-training | Unlabeled corpus | Adapts language knowledge |
| Cheaper, faster model near a large model's quality | Distillation | Representative prompts, optionally teacher responses | Teacher teaches a smaller student |
| Quality defined by a scoring function | Reinforcement fine-tuning | Prompts plus grader | Optimizes reward |

## PEFT, LoRA, QLoRA

PEFT freezes most weights and trains few parameters. **LoRA** adds low-rank matrices to selected layers; key knobs are rank `r`, `lora_alpha`, dropout and `target_modules`. **QLoRA** loads the frozen base in 4-bit precision (NF4) and trains LoRA adapters, cutting memory further, at some cost in speed and possibly quality. Adapters are small and can be swapped per task, or merged into the base for serving (merging a 4-bit base needs care; reload in higher precision first). "Model size reduction" techniques as a standalone skill are **de-emphasized in C02**.

## Bedrock customization

`CreateModelCustomizationJob` takes `customizationType` (`FINE_TUNING`, `CONTINUED_PRE_TRAINING`, `DISTILLATION`, plus newer options), a base model, S3 data, an output location, a service role and model-specific hyperparameters. Use VPC configuration and a KMS key for sensitive data.

Current caveats (verify before relying on them):

- The fine-tuning support table lists specific Nova, Llama, Titan image/embedding and Claude 3 Haiku entries, mostly in one or two regions. Claude 3 Haiku is also at or past end of life in many regions.
- Continued pre-training was historically offered for Titan Text models. Confirm that any base model still supports it; otherwise do it on SageMaker AI or HyperPod.
- Data formats are model-specific, for example the conversation schema for Nova versus prompt/completion JSON Lines for some others.

## Is Provisioned Throughput still required?

**Not always.** Bedrock supports **on-demand custom model deployment** (`CreateCustomModelDeployment`; invoke the deployment ARN) for a limited list: currently Nova Micro, Lite, Pro and Nova 2 Lite in us-east-1, and Llama 3.3 70B Instruct in us-west-2, for models customized on or after July 16, 2025. Other custom models still need Provisioned Throughput.

| Inference option | Billing shape | Choose when |
|---|---|---|
| On-demand custom deployment | Per token | Supported model, variable traffic |
| Provisioned Throughput | Hourly model units, optional commitment | Steady high load or unsupported for on-demand |
| Custom Model Import | On-demand, by active model copies | Open-weight model trained elsewhere in a supported architecture (for example Llama, Mistral, Mixtral, Qwen, GPT-OSS), Hugging Face safetensors |
| SageMaker real-time endpoint | Instance hours | Full control, any container-supported model |
| SageMaker inference components | Shared instances, per-component scaling | Many models or LoRA adapters sharing GPUs |
| SageMaker asynchronous or batch | Instance time while processing | Large payloads or offline jobs |

Custom Model Import limits include no embedding models, size and context caps, supported regions only, and no batch inference; imported models are called with `InvokeModel`.

## SageMaker JumpStart

`JumpStartEstimator` and `JumpStartModel` fine-tune and deploy catalog models. Gated models require accepting the EULA (`accept_eula`). SageMaker AI also offers serverless model customization for selected model families.

## Exam traps

1. Fine-tuning is not the fix for fast-changing facts.
2. Distillation produces a student; it does not shrink the teacher's file.
3. Training loss falling while validation loss rises indicates overfitting: fewer epochs, better data.
4. Custom Model Import is for importing weights, not for training.
5. Provisioned Throughput bills while it exists, even if idle.
6. Sensitive data in training sets can be memorized; sanitize first.

## Enterprise use case

A telecom distills a large model into a Nova student for call-intent classification, deploys it on demand, and keeps tariff facts in a knowledge base. A separate LoRA adapter per brand voice runs on shared SageMaker inference components.

## Lab

Files: `bedrock_customize.py`, `qlora_finetune.py`. Extra packages for QLoRA: `torch`, `transformers`, `peft`, `bitsandbytes`, `accelerate`, `datasets` (GPU required).

```bash
python bedrock_customize.py train --region <r> --job-name <j> --model-name <m> --role-arn <arn> \
  --base-model <customizable-model-id> --train-s3 s3://<b>/train.jsonl --output-s3 s3://<b>/out/ --hp epochCount=2
python bedrock_customize.py status --region <r> --job-name <j>
python bedrock_customize.py deploy --region <r> --model-arn <arn> --deployment-name <d>
python qlora_finetune.py --base-model <hf-model-or-path> --train-file train.jsonl --output-dir adapter
```

QLoRA input lines are `{"prompt": "...", "completion": "..."}`. Hyperparameter names vary by base model.

## Cost and cleanup

Training bills by tokens or compute, and model storage bills monthly. Delete in order: `delete-deployment` (or `delete-provisioned`), then `delete-model`. Remove imported models, endpoints and S3 data.

## Scenario questions

### Q1
A team must fine-tune a mid-size open model on a single 24 GB GPU. Which technique best fits?

- A. Continued pre-training of all weights in FP32
- B. QLoRA
- C. RAG
- D. Provisioned Throughput

<details><summary>Answer</summary>

**Correct: B.** A quantized frozen base plus small adapters greatly reduces memory.
- A is wrong: it needs far more memory.
- C is wrong: retrieval is not fine-tuning.
- D is wrong: it is inference capacity.
</details>

### Q2
A large model is accurate for intent classification but too slow and costly. Many unlabeled production prompts are available. Which option fits best?

- A. Distillation with the large model as teacher and a smaller student
- B. Raise the temperature
- C. Add a reranker
- D. Import the same large model with Custom Model Import

<details><summary>Answer</summary>

**Correct: A.** Teacher outputs on real prompts train a faster student.
- B is wrong: no speed or accuracy gain.
- C is wrong: rerankers order retrieved text.
- D is wrong: the model stays large.
</details>

### Q3
A company customized a supported Nova model after July 2025 in us-east-1. Traffic is sporadic. Which serving choice avoids paying for idle capacity?

- A. Provisioned Throughput with a six-month commitment
- B. A large always-on SageMaker endpoint
- C. On-demand custom model deployment
- D. Re-run training for each request

<details><summary>Answer</summary>

**Correct: C.** Eligible models can be deployed on demand and billed by usage.
- A is wrong: committed hourly cost accrues while idle.
- B is wrong: instance hours accrue, and Bedrock Nova weights are not exported for it this way.
- D is wrong: training is not inference.
</details>

### Q4
Data scientists fine-tuned a Llama model on SageMaker AI and want serverless-style Bedrock inference. What should they use?

- A. A Bedrock knowledge base
- B. `CreatePrompt`
- C. Bedrock distillation
- D. Bedrock Custom Model Import with the safetensors files in S3, after checking architecture and limits

<details><summary>Answer</summary>

**Correct: D.** Import brings supported open-weight models into Bedrock.
- A is wrong: it indexes documents.
- B is wrong: it stores prompts.
- C is wrong: it trains a student and does not import weights.
</details>

### Q5 (Select TWO)
During fine-tuning, training loss keeps dropping while validation loss rises after epoch 2. What should the engineer do?

- A. Stop earlier or reduce epochs
- B. Add more diverse, representative training examples
- C. Remove the validation set
- D. Triple the learning rate
- E. Buy more model units

<details><summary>Answer</summary>

**Correct: A and B.** Both counter overfitting.
- C is wrong: it hides the problem.
- D is wrong: it risks instability.
- E is wrong: serving capacity does not affect training fit.
</details>
