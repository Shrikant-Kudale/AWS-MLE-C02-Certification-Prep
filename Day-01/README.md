# Day 01: Exam Blueprint, the AWS ML and GenAI Stack, and Environment Validation

**Curriculum date:** 2026-10-01 (schedule label)
**Domain:** Orientation across all four domains
**Task mapping:** Overview of Tasks 1.1 through 4.3

## Exam facts

| Item | Value |
|---|---|
| Exam code | MLA-C02 (sometimes informally called "MLE-C02") |
| Beta | From 2026-09-29: 85 questions, 170 minutes |
| General availability | 2027-01-14 |
| Question types | Multiple choice and multiple response only |

| Domain | Name (short) | Weight |
|---|---|---|
| 1 | Data preparation for ML and AI | 28% |
| 2 | ML model and foundation model (FM) development | 24% |
| 3 | Deployment and orchestration of ML and AI workflows | 24% |
| 4 | Operating, monitoring, and securing ML and AI solutions | 24% |

Tasks: 1.1 collect and store, 1.2 transform and engineer features, 1.3 data quality and bias; 2.1 choose an approach, 2.2 train, fine-tune and customize, 2.3 evaluate; 3.1 deployment infrastructure, 3.2 provision resources, 3.3 orchestration and CI/CD; 4.1 monitor, 4.2 cost and performance, 4.3 security.

## What is different from MLA-C01

Domain 2 drops from 26% to 24% and Domain 3 rises from 22% to 24%. The twelve tasks map one to one, with titles widened to include AI and FMs. See the [official comparison](https://docs.aws.amazon.com/aws-certification/latest/machine-learning-engineer-associate-02/mla-02-comparison.html).

| Area | New or expanded in C02 |
|---|---|
| Data | Vector databases (OpenSearch Service, RDS pgvector, S3), multimodal ingestion, embeddings, RAG chunking, PII redaction, FM tuning data |
| Models | Bedrock FM selection, fine-tuning strategies, RAG patterns, BLEU, ROUGE, BERTScore, LLM-as-a-judge, human evaluation |
| Deployment | FM deployment options, Custom Model Import, agents and agent protocols, knowledge bases, agent state, Prompt Management |
| Operations | Agent monitoring, token and embedding cost tracking, Bedrock API keys, Guardrails, CodeGuru and Amazon Inspector |

Removed or **de-emphasized in C02**: EFS/FSx training-data loading configuration, SageMaker Neo edge optimization, bring your own container (BYOC), model size reduction, the custom-dataset fine-tuning skill wording, EventBridge infrastructure monitoring, and the capacity troubleshooting item (provisioned concurrency, quotas, auto scaling). Removal of a skill statement does not mean a service can never appear as an answer option.

## Service availability changes to know

AWS announced that from **2026-07-30** several features stop accepting new customers, including Amazon Bedrock Agents (now "Agents Classic"), Amazon Kendra, Amazon Q Business, and SageMaker Clarify, Ground Truth, A2I, Model Monitor, Debugger and Role Manager. Existing customers can continue to use them ([announcement](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-service-availability/)). Exam content may lag such changes, so learn what each feature does and what AWS now recommends instead (for agents, Amazon Bedrock AgentCore). Verify the current status before designing anything real.

## Architecture guide: the stack

```
+---------------------------------------------------------------------------+
| Applications and agents                                                   |
|   Amazon Bedrock AgentCore (runtime, memory, gateway, identity,           |
|   observability) | agent frameworks such as Strands Agents                |
+---------------------------------------------------------------------------+
| Foundation model layer                                                    |
|   Amazon Bedrock: model inference, Knowledge Bases, Guardrails,           |
|   Evaluations, Prompt Management, model customization, Custom Model Import|
+---------------------------------------------------------------------------+
| ML platform layer                                                         |
|   Amazon SageMaker AI: Studio, Processing, Training, Pipelines,           |
|   Feature Store, Model Registry, endpoints, JumpStart, MLflow             |
+---------------------------------------------------------------------------+
| AI services (pre-trained APIs): Comprehend, Textract, Transcribe,         |
|   Translate, Rekognition, Polly                                           |
+---------------------------------------------------------------------------+
| Data layer: S3, S3 Vectors, Glue, Athena, EMR, Redshift, Kinesis, MSK,    |
|   OpenSearch Service, Aurora/RDS PostgreSQL with pgvector                 |
+---------------------------------------------------------------------------+
| Cross-cutting: IAM, KMS, VPC, CloudWatch, CloudTrail, CI/CD, IaC          |
+---------------------------------------------------------------------------+
```

## Decision table: which layer solves the problem?

| Need | First choice | Why | Move down a layer when |
|---|---|---|---|
| Standard task (OCR, transcription, PII, sentiment) | AI service | No training, quickest path | Accuracy on your domain is insufficient |
| Generation, summarization, Q&A over documents | Amazon Bedrock FM, plus RAG | Managed inference, no hosting | You need weights or hosting control |
| Open-weight model with full hosting control | SageMaker JumpStart or endpoints | Instance and container control | You do not want to manage capacity |
| Tabular prediction on your own data | SageMaker AI (built-in algorithm or script mode) | FMs are costly and poorly suited to this | Rarely |
| Multi-step tool-using workflow | Agent on AgentCore | Managed session isolation, memory, tool access | A fixed workflow suffices (use Step Functions) |

## IAM prerequisites

Use temporary credentials (IAM Identity Center or role assumption) instead of long-lived access keys. Keep two identities separate:

1. **Your human or CI identity**, which calls APIs and passes roles (`iam:PassRole`).
2. **Service execution roles**, assumed by SageMaker, Glue or Bedrock to read data and write outputs. Their trust policy names the service principal.

The file `readonly_policy.json` grants only the list, get and simulate calls used by the validator.

## Exam traps

- A role with the right permissions policy still fails if its **trust policy** omits the service principal.
- Creating a training job requires `iam:PassRole` on the execution role, in addition to the SageMaker action.
- Bedrock model availability differs by Region. Listing a model does not prove you may invoke it: some models require first-use details or an inference profile for cross-Region inference.
- "Least operational overhead" usually points to a managed service; "full control of the container or instance" points to SageMaker hosting.
- Do not choose an FM when a simple regression or classification model meets the requirement more cheaply.

## Enterprise use case

A regional insurer onboarding thirty data scientists runs the validator in each new SageMaker Studio space and CI runner. The JSON output is stored as onboarding evidence, and failures show exactly which API is denied or unavailable in the Region, before anyone spends time debugging a failed job.

## Lab

Files: `validate_prereqs.py`, `readonly_policy.json`.

1. Create a virtual environment and install the repository root `requirements.txt`.
2. Authenticate, for example with `aws sso login --profile <your profile name>`.
3. Attach `readonly_policy.json` to a lab permission set or role.
4. Run `python validate_prereqs.py --region us-east-1 --profile mylab`.
5. Optionally add `--execution-role-arn` with a SageMaker role ARN to inspect its trust policy and simulate key actions.
6. Fix each `FAIL`; review each `WARN`. The exit code is 1 when any required check fails.

**Cost and cleanup:** the validator only calls read and simulate APIs and creates nothing. Detach the lab policy when finished.

## Scenario questions

### Question 1
A team must extract text and table cells from scanned claim forms with the least development effort. What should they use?

- A. Train an object detection model in SageMaker AI
- B. Amazon Textract
- C. Amazon Comprehend
- D. A Bedrock embedding model

<details><summary>Answer and rationale</summary>

**Answer: B**

- A is wrong: custom training adds labeling and hosting effort for a solved problem.
- B is correct: Textract is a managed service for text, forms and tables in documents.
- C is wrong: Comprehend analyzes text that has already been extracted.
- D is wrong: embeddings represent content as vectors; they do not return table cells.
</details>

### Question 2
A user starts a SageMaker training job and receives an error that they are not authorized to perform `iam:PassRole`. What is the best fix?

- A. Add `sagemaker.amazonaws.com` to the user's permissions policy as a resource
- B. Give the execution role administrator access
- C. Create access keys for the execution role
- D. Allow the user `iam:PassRole` on that execution role, conditioned on the SageMaker service

<details><summary>Answer and rationale</summary>

**Answer: D**

- A is wrong: a service principal is not a resource in a permissions policy.
- B is wrong: the failure is on the caller, and broad access breaks least privilege.
- C is wrong: roles do not have long-lived access keys.
- D is correct: the caller needs PassRole, ideally scoped with `iam:PassedToService`.
</details>

### Question 3
Which TWO skills are new emphases in MLA-C02 compared with MLA-C01? (Select TWO.)

- A. Configuring vector databases for AI workloads
- B. Optimizing models for edge devices with SageMaker Neo
- C. Monitoring agent performance and coordination
- D. Bringing your own container to SageMaker
- E. Reducing model size through pruning

<details><summary>Answer and rationale</summary>

**Answers: A, C**

- A is correct: vector database configuration was added under Task 1.1.
- B is wrong: this was removed.
- C is correct: agent monitoring was added under Task 4.1.
- D is wrong: BYOC was removed.
- E is wrong: model size reduction was removed.
</details>

### Question 4
A company wants a production agent with isolated user sessions, managed memory and secure tool access, using an open-source agent framework. The company is a new AWS customer. Which option fits best?

- A. Amazon Bedrock AgentCore
- B. Amazon Bedrock Agents Classic
- C. A single long-running EC2 instance with a local database
- D. Amazon Q Business

<details><summary>Answer and rationale</summary>

**Answer: A**

- A is correct: AgentCore provides managed runtime, memory, gateway and identity components and works with different frameworks.
- B is wrong: it is closed to new customers from 2026-07-30.
- C is wrong: it leaves isolation, scaling and credential handling to the company.
- D is wrong: it is an assistant product, also closed to new customers, not a host for custom framework code.
</details>

### Question 5
A SageMaker job fails with an error stating the execution role cannot be assumed. The role has full S3 and SageMaker permissions. What is the most likely cause?

- A. The S3 bucket uses SSE-S3 encryption
- B. The user has not enabled MFA
- C. The role's trust policy does not allow `sagemaker.amazonaws.com` to call `sts:AssumeRole`
- D. The role name is longer than 20 characters

<details><summary>Answer and rationale</summary>

**Answer: C**

- A is wrong: SSE-S3 does not affect role assumption.
- B is wrong: the user's MFA state does not control the service assuming a role.
- C is correct: assumption is governed by the trust policy.
- D is wrong: IAM role names may be up to 64 characters.
</details>
