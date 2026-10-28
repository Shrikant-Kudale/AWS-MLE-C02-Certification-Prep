# Day 28: Least Privilege, Network Isolation and Encryption

**Curriculum date:** 2026-10-28 (schedule label)
**Domain 4:** Operating, Monitoring, and Securing ML and AI Solutions (24%)
**Task 4.3:** Secure ML and AI workloads and model endpoints

## Architecture guide

```text
App in private subnet ─> interface endpoint (bedrock-runtime / sagemaker.runtime) ─> service
Training container (isolated) <─ S3 channels moved by SageMaker
S3 gateway endpoint, KMS CMK, CloudTrail
```

## Controls

- **Execution roles:** scope S3 prefixes, KMS keys, ECR repositories and log groups. Limit `iam:PassRole` to the exact role with `iam:PassedToService`.
- **PrivateLink:** interface endpoints such as `com.amazonaws.<region>.sagemaker.api`, `...sagemaker.runtime`, `...bedrock-runtime`; use endpoint policies and security groups. S3 offers a gateway endpoint.
- **VPC mode** routes job or model traffic through your subnets. **`EnableNetworkIsolation=True`** blocks the container's outbound network calls, including to AWS APIs; SageMaker still transfers input and output data.
- **Encryption:** `VolumeKmsKeyId`, output `KmsKeyId`, endpoint configuration `KmsKeyId`, `EnableInterContainerTrafficEncryption` for distributed training, TLS in transit.
- **CI/CD scanning:** Amazon Inspector scans ECR images and Lambda code. CodeGuru Security has been discontinued and CodeGuru Reviewer closed to new repository associations in late 2025 (verify); the exam guide still names CodeGuru.

## FM credential choice

| Credential | Use | Notes |
|---|---|---|
| IAM role (temporary) | Production workloads | Preferred; fine-grained and auditable |
| Short-term Bedrock API key | Tools needing a bearer token | Expires with a limited session |
| Long-term Bedrock API key | Exploration | Set expiry; restrict with policy; rotate and revoke |
| IAM user access keys | Avoid | Long-lived secret |

## Network decision table

| Requirement | Control |
|---|---|
| Private API access without internet | Interface VPC endpoint |
| Container must make no network calls | Network isolation |
| Container must reach a private database | VPC mode, no isolation |
| Prevent use outside your endpoint | IAM or SCP condition such as `aws:SourceVpce` |
| Audit who called an API | CloudTrail |

## Exam traps

- Encryption does not grant or restrict identity permissions by itself; check both key and IAM policy.
- Interface endpoints do not remove the need for authorization.
- Inter-container encryption can lengthen training.
- `kms:Decrypt` is needed to read SSE-KMS data.

## Enterprise use case

A hospital trains in private subnets with isolation, customer managed keys and prefix-scoped roles, and calls Bedrock only through an endpoint with a model-restricted policy.

## Lab, cost and cleanup

Deploy `secure-network.yaml` with your VPC, subnets, bucket and model ARN. Interface endpoints bill per hour per Availability Zone. Attach the output policy to a test role, call a model from inside the VPC, then delete the stack after detaching the policy. The KMS key is retained to protect data; schedule deletion only when nothing needs it.

## Scenario questions

### Q1
A training container processes sensitive data and must make no outbound calls, while still reading S3 input channels.

A. Public subnet with a security group
B. Network isolation enabled on the training job
C. Block all S3 access with a bucket policy
D. A NAT gateway

<details><summary>Answer</summary>

**B.** SageMaker moves channel data while the container has no network access.
A and D permit egress. C breaks input access.
</details>

### Q2
A private application must call Bedrock models without internet routing.

A. Interface endpoint for `bedrock-runtime`
B. Gateway endpoint for Bedrock
C. Internet gateway
D. Only a `bedrock` control plane endpoint

<details><summary>Answer</summary>

**A.** Inference uses the runtime endpoint.
B does not exist for Bedrock. C uses public routing. D serves management APIs.
</details>

### Q3
A job gets access denied reading SSE-KMS objects although `s3:GetObject` is allowed.

A. Add more instances
B. Make the bucket public
C. Grant `kms:Decrypt` in identity and key policy
D. Disable CloudTrail

<details><summary>Answer</summary>

**C.** Decryption permission is required.
A and D are unrelated. B exposes data.
</details>

### Q4
Which credential is best for a Lambda function calling a model in production?

A. Long-term API key in environment variables
B. Root access keys
C. IAM user keys in code
D. The function's IAM execution role

<details><summary>Answer</summary>

**D.** Temporary credentials are rotated automatically.
A, B and C introduce long-lived secrets.
</details>

### Q5 (choose TWO)
Which add vulnerability detection to an ML delivery pipeline?

A. AWS Budgets
B. Amazon Inspector scanning of container images
C. S3 Transfer Acceleration
D. Code security scanning that fails the build on severe findings
E. Auto scaling

<details><summary>Answer</summary>

**B and D.** They find and gate vulnerabilities.
A tracks spend. C and E address performance.
</details>
