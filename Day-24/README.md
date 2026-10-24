# Day 24: CI/CD for ML and AI

**Curriculum date:** 2026-10-24 (schedule label)
**Domain 3:** Deployment and Orchestration of ML and AI Workflows (24%)
**Task 3.3:** Implement automated orchestration and CI/CD pipelines

## Architecture guide

```text
Git push -> CI (tests, IaC validation, prompt tests) -> start SageMaker Pipeline
  -> register PendingManualApproval -> reviewer + metric gate -> Approved
  -> deploy staging account -> smoke test -> manual approval -> deploy prod account
```

Source can be GitHub, GitLab or CodeCommit through CodePipeline (external Git uses AWS CodeConnections). AWS closed CodeCommit to new customers in 2024 and announced in late 2025 that it was open again; check the current status.

## Tool decision table

| Tool | Role | Choose when |
|---|---|---|
| CodePipeline | Release orchestration | AWS-native stages, approvals, cross-account actions |
| CodeBuild | Build and test runner | Managed builds from `buildspec.yml` |
| CodeDeploy | Application deployment | EC2, Lambda, ECS traffic shifting |
| GitHub Actions | CI in the repository | Team works in GitHub; use OIDC roles |
| SageMaker Pipelines | ML DAG | Data, training, evaluation, registration |

## Multi-account promotion

Keep the model package group in a shared or tooling account with a resource policy for consumer accounts. Artifacts need an S3 bucket policy and a customer managed KMS key policy that lets the target account decrypt; ECR images need repository permissions. The pipeline assumes a deployment role in each target account.

## GitHub Actions with OIDC

The workflow requests `id-token: write`; the IAM role trust policy restricts the `sub` claim to your repository and branch or environment. No long-lived access keys are stored.

## Testing AI releases

- Unit tests for features and handlers; data quality gates.
- Metric gates against the current production model, not only a fixed threshold.
- **Prompt regression tests:** a versioned set of cases with required and forbidden content.
- **Agent versioning:** publish immutable versions and shift an alias or endpoint to them; roll back by repointing.
- Pin fine-tuned model, prompt, guardrail and knowledge base versions together in a release manifest.

## Exam traps

- `Approved` is a governance state; something must react to it to deploy.
- Cross-account failures are often KMS key policy failures.
- OIDC trust policies without a `sub` condition are far too broad.

## Enterprise use case

A bank requires a second person to approve each model. CI evaluates the candidate and records evidence; the reviewer approves; the same artifact moves through staging to production.

## Lab, cost and cleanup

1. Copy `github-actions.yml` to `.github/workflows/ml-release.yml` and set repository variables `AWS_ROLE_ARN`, `AWS_REGION`, `MODEL_PACKAGE_GROUP`.
2. Or use `buildspec.yml` in CodeBuild with the same environment variables.
3. `python promote_model.py --region R --group G --min-auc 0.8` reports the gate; add `--approve` to change status.
4. Run `python prompt_tests.py --region R --model-id M --cases cases.json`. Cases: `[{"prompt":"...","must_include":["..."],"must_exclude":["..."]}]`.

Builds, pipeline executions and model calls bill. Delete lab pipelines, build projects, roles and model packages.

## Scenario questions

### Q1
GitHub Actions must deploy to AWS without stored access keys.

A. Commit keys to an encrypted file
B. Use the root user
C. Share one IAM user across repositories
D. Assume an IAM role through OIDC with restricted claims

<details><summary>Answer</summary>

**D.** It issues short-lived credentials.
A and C keep long-lived secrets. B violates least privilege.
</details>

### Q2
A production account cannot read an approved model artifact encrypted with SSE-KMS in the tooling account. Bucket access is already allowed. What is the likely gap?

A. KMS key policy and IAM permission to decrypt
B. Instance quota
C. Auto scaling policy
D. CloudWatch log retention

<details><summary>Answer</summary>

**A.** Cross-account decryption needs both key policy and identity permission.
B, C and D do not control object decryption.
</details>

### Q3
Which gate best prevents a worse model from replacing the current one?

A. Check that training finished
B. Check artifact size
C. Compare candidate metrics with the production baseline on the same held-out data
D. Approve every model automatically

<details><summary>Answer</summary>

**C.** It measures regression directly.
A and B say little about quality. D removes the gate.
</details>

### Q4
A prompt change must not break required answer behavior. What belongs in CI?

A. A larger context window
B. Versioned prompt regression tests that fail the build
C. Manual spot checks after release
D. Deleting old prompt versions

<details><summary>Answer</summary>

**B.** Automated tests catch regressions before release.
A is unrelated. C is late. D prevents rollback.
</details>

### Q5 (choose TWO)
Which practices support quick, safe rollback of an agent or model release?

A. Overwriting the artifact in place
B. Immutable versions
C. Using the `latest` image tag
D. A release alias or pointer that can be repointed
E. Editing production resources by hand

<details><summary>Answer</summary>

**B and D.** The previous version remains intact and traffic can return to it.
A, C and E destroy reproducibility.
</details>
