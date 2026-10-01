# AWS Certified Machine Learning Engineer - Associate (MLA-C02) Study Repository

A 31-day study and lab curriculum. The folder is named MLE-C02; AWS's exam code is **MLA-C02**.

> The October 2026 dates are **schedule labels** for the curriculum, not a record of when the work was done. Materials were drafted with AI assistance. **No code or template here has been run or validated.** Verify service facts against current AWS documentation.

## Exam facts

Beta from September 29, 2026 (85 questions, 170 minutes); general availability announced for January 14, 2027. Multiple choice and multiple response. Check the AWS certification page before booking.

| Domain | Weight | Tasks | Days |
|---|---|---|---|
| 1. Data Preparation for ML and AI | 28% | 1.1 Collect and store; 1.2 Transform and engineer features; 1.3 Data quality and bias | 2-8 |
| 2. ML Model and Foundation Model (FM) Development | 24% | 2.1 Choose approaches; 2.2 Train and customize; 2.3 Evaluate | 9-16 |
| 3. Deployment and Orchestration of ML and AI Workflows | 24% | 3.1 Deployment infrastructure; 3.2 Provision resources; 3.3 Orchestration and CI/CD | 17-24 |
| 4. Operating, Monitoring, and Securing ML and AI Solutions | 24% | 4.1 Monitor; 4.2 Cost and performance; 4.3 Security | 25-29 |

## Availability changes to check before building

The day guides record these; AWS can change them, so confirm current status.

- Closed to new customers from July 30, 2026: SageMaker Clarify, Model Monitor, Ground Truth, A2I, Debugger, Role Manager, and Amazon Bedrock Agents (now Agents Classic). See Day 01. Labs relying on them may fail in a new account, though exam questions may still cover the concepts.
- SageMaker Experiments (Classic) is limited to Studio Classic; use MLflow (Day 14).
- Content removed or reduced in C02 (EFS/FSx loading configuration, edge optimization with Neo, bring-your-own-container, model size reduction) is marked de-emphasized where covered.

## Service decision cheat sheet

| Need | First choice | Alternative when |
|---|---|---|
| Managed Spark ETL | Glue | EMR for cluster control |
| Visual data preparation | Data Wrangler | Glue for scheduled code jobs |
| Stream with replay | Kinesis Data Streams | MSK for Kafka; Firehose for managed delivery |
| Low-latency and historical features | Feature Store online + offline | |
| Vector search | OpenSearch | Aurora pgvector for SQL; S3 Vectors for low-cost, less frequent queries |
| Private knowledge for an FM | RAG | Fine-tune for behavior or style |
| Steady low-latency inference | Real-time | Serverless for idle/spiky traffic |
| Large payload or long processing | Asynchronous | Batch Transform for offline datasets |
| Many small models | Multi-model endpoint | Inference components for per-model resources |
| Imbalanced classification | PR-AUC, recall, precision | ROC-AUC for overall ranking |
| ML workflow | SageMaker Pipelines | Step Functions across services; MWAA for Airflow |
| Offline FM processing | Bedrock batch | Flex tier for latency-tolerant calls |
| Content safety | Bedrock Guardrails | |
| Private API access | PrivateLink | Gateway endpoint for S3 |

## 31-day roadmap

About 2-3 hours a day: read the guide, answer the questions before opening rationales, adapt the lab, record what you learned.

| Folder | Schedule | Domain | Task | Topic |
|---|---|---|---|---|
| [Day-01](Day-01/README.md) | Oct 1 | - | Overview | Exam blueprint, AWS ML/GenAI stack, prerequisite validator |
| [Day-02](Day-02/README.md) | Oct 2 | 1 | 1.1 | Storage architecture and ML data formats |
| [Day-03](Day-03/README.md) | Oct 3 | 1 | 1.1 | Batch and streaming ingestion |
| [Day-04](Day-04/README.md) | Oct 4 | 1 | 1.1 | Vector databases for generative AI |
| [Day-05](Day-05/README.md) | Oct 5 | 1 | 1.2 | Feature engineering with Data Wrangler, Glue and processing jobs |
| [Day-06](Day-06/README.md) | Oct 6 | 1 | 1.2 | SageMaker Feature Store |
| [Day-07](Day-07/README.md) | Oct 7 | 1 | 1.3 | Data quality validation |
| [Day-08](Day-08/README.md) | Oct 8 | 1 | 1.3 | Bias, class imbalance and AI data integrity |
| [Day-09](Day-09/README.md) | Oct 9 | 2 | 2.1 | Traditional ML and built-in algorithms |
| [Day-10](Day-10/README.md) | Oct 10 | 2 | 2.1 | Foundation model selection and Converse API |
| [Day-11](Day-11/README.md) | Oct 11 | 2 | 2.1 | Knowledge bases and RAG |
| [Day-12](Day-12/README.md) | Oct 12 | 2 | 2.1 | Agentic workflows |
| [Day-13](Day-13/README.md) | Oct 13 | 2 | 2.2 | Distributed training, Spot and checkpointing |
| [Day-14](Day-14/README.md) | Oct 14 | 2 | 2.2 | Hyperparameter optimization and experiment tracking |
| [Day-15](Day-15/README.md) | Oct 15 | 2 | 2.2 | Foundation model customization |
| [Day-16](Day-16/README.md) | Oct 16 | 2 | 2.3 | Model and AI evaluation |
| [Day-17](Day-17/README.md) | Oct 17 | 3 | 3.1 | Inference hosting options |
| [Day-18](Day-18/README.md) | Oct 18 | 3 | 3.1 | Multi-model, multi-container and inference components |
| [Day-19](Day-19/README.md) | Oct 19 | 3 | 3.1 | FM serving, quantization and cross-Region inference |
| [Day-20](Day-20/README.md) | Oct 20 | 3 | 3.2 | Infrastructure as code |
| [Day-21](Day-21/README.md) | Oct 21 | 3 | 3.2,3.3 | Blue/green, canary and shadow deployments |
| [Day-22](Day-22/README.md) | Oct 22 | 3 | 3.3 | SageMaker Pipelines |
| [Day-23](Day-23/README.md) | Oct 23 | 3 | 3.3 | Step Functions, EventBridge and MWAA |
| [Day-24](Day-24/README.md) | Oct 24 | 3 | 3.3 | CI/CD for ML and AI |
| [Day-25](Day-25/README.md) | Oct 25 | 4 | 4.1 | Drift, quality and bias monitoring |
| [Day-26](Day-26/README.md) | Oct 26 | 4 | 4.1 | Observability and troubleshooting |
| [Day-27](Day-27/README.md) | Oct 27 | 4 | 4.2 | Scaling and cost optimization |
| [Day-28](Day-28/README.md) | Oct 28 | 4 | 4.3 | IAM, network isolation and encryption |
| [Day-29](Day-29/README.md) | Oct 29 | 4 | 4.3 | Guardrails, responsible AI and compliance |
| [Day-30](Day-30/README.md) | Oct 30 | - | All | 85-question practice exam and quiz scorer |
| [Day-31](Day-31/README.md) | Oct 31 | - | All | Capstone platform |

## Setup

Python 3.10+ recommended. `pip install -r requirements.txt`; some days list extra packages. Labs create billable resources: use a sandbox account, set a budget, and follow each cleanup step. Day 30: `python Day-30/quiz.py`.

## Tracking your progress in Git

```bash
python commit_progress.py setup
python commit_progress.py day 1 -m "Study Day 01: notes and validator changes"
git remote add origin <your-repository-url>
git push -u origin main
```

Commits carry the real time you make them. Commit a day after you have worked on it and changed or added something, such as a `NOTES.md` in that folder.
