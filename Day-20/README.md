# Day 20: Provisioning ML and RAG Infrastructure as Code

**Curriculum date:** 2026-10-20 (schedule label)
**Domain:** 3 - Deployment and orchestration | **Task:** 3.2 Provision resources and automate infrastructure

## Architecture guide

```
VPC (existing, private subnets)
  Studio apps (VpcOnly) --443--> interface endpoints: SageMaker API/Runtime/Studio,
        |                        Bedrock runtimes, STS, Logs, KMS, ECR
        +--- gateway endpoint ---> S3 data bucket (SSE-KMS, TLS only)
                                        | knowledge/ prefix
Bedrock Knowledge Base (service role) <-+--> embedding model --> S3 Vectors index (SSE-KMS)
```

`ml-platform.yaml` (CloudFormation) and `main.tf` (Terraform) build the same design.

### Dependencies that matter
- A `VpcOnly` Domain sends app traffic through your VPC. Without endpoints (or NAT), apps cannot reach AWS APIs or pull images.
- Interface endpoints need private DNS and a security group allowing 443 from clients. S3 uses a **gateway** endpoint attached to route tables.
- The vector index **dimension** must equal the embedding model output. Changing dimension or distance metric replaces the index, so re-ingest.
- Bedrock Knowledge Bases store chunk text in vector metadata; S3 Vectors indexes should mark `AMAZON_BEDROCK_TEXT` and `AMAZON_BEDROCK_METADATA` non-filterable because filterable metadata is size-limited.
- With a customer managed key, both the service role and the S3 Vectors indexing service principal need key permissions.
- Creating a data source does not ingest it. Start an ingestion job after deployment (Day 23).

## CloudFormation versus Terraform versus CDK

| Aspect | CloudFormation | Terraform | AWS CDK |
|---|---|---|---|
| Language | YAML/JSON | HCL | General-purpose code, synthesizes CloudFormation |
| State | Managed by AWS stacks | State file; use a secured remote backend with locking | CloudFormation stacks |
| Preview | Change sets | `plan` | `cdk diff` |
| Failure | Automatic rollback by default | Partial apply remains; fix and re-apply | CloudFormation rollback |
| Drift | Drift detection | `plan` shows differences | CloudFormation drift detection |
| Multi-account | StackSets | Provider aliases, pipelines | CDK pipelines |
| Multi-cloud | No | Yes | Primarily AWS |

## Exam traps

1. `PublicInternetOnly` is the default Domain network mode. Private requirements call for `VpcOnly`.
2. An S3 gateway endpoint has no security group and does nothing unless route tables are associated.
3. Do not confuse `bedrock`, `bedrock-runtime`, `bedrock-agent` and `bedrock-agent-runtime` endpoints: control plane versus inference, and knowledge base management versus retrieval.
4. `DeletionPolicy: Retain` protects data from stack deletion; `UpdateReplacePolicy` protects it during replacement.
5. Terraform state can contain sensitive values. Encrypt it and restrict access.
6. Cross-stack references (`Export`/`ImportValue`) block deletion of the exporting value while in use.
7. Deleting a Domain does not necessarily delete its home EFS volume. CloudFormation retains it by default; the Terraform lab explicitly deletes it. (Training data loading from EFS or FSx is de-emphasized in C02.)

Bedrock Agents is now "Agents Classic" and closed to new customers from 2026-07-30; Knowledge Bases are not affected. AWS also offers a managed knowledge base type; this lab uses the customer-selected vector store form.

## Enterprise use case

A healthcare company stamps identical ML workspaces into dev, test and prod accounts. A pipeline runs change sets (or reviewed Terraform plans), policy checks reject unencrypted resources, and each account supplies its own VPC parameters. Analysts query approved documents through a private knowledge base.

## Lab

CloudFormation:

1. `aws cloudformation deploy --template-file ml-platform.yaml --stack-name day20 --capabilities CAPABILITY_IAM --parameter-overrides VpcId=VPC PrivateSubnetIds=S1,S2 PrivateRouteTableIds=RT1,RT2 EmbeddingModelId=ID EmbeddingDimensions=N`
2. Upload documents under `knowledge/`, then `aws bedrock-agent start-ingestion-job --knowledge-base-id KB --data-source-id DS`.

Terraform alternative: `terraform init`, `terraform plan -out plan.bin` with the variables, `terraform apply plan.bin`.

Your VPC must have DNS support and DNS hostnames enabled, and must not already hold conflicting endpoints. Interactive Studio use may need more endpoints for the features you enable.

**Cleanup and cost warning:** interface endpoints bill per hour per Availability Zone, and running Studio apps bill. Stop and delete apps and spaces first. Then delete the stack, keeping the vector store and role until the data source deletion finishes. The CloudFormation bucket and KMS key are retained deliberately, and the Domain's EFS volume may remain; delete them manually when sure. For Terraform, empty all bucket versions before `terraform destroy`; the key enters a deletion waiting period.

## Practice questions

### Q1
A Studio Domain in `VpcOnly` mode has private subnets without NAT. Notebooks cannot call `InvokeEndpoint`. What is the most likely fix?

A. Enable S3 versioning
B. Create a SageMaker Runtime interface endpoint with private DNS and allow port 443
C. Assign a public IP to the endpoint
D. Change `AuthMode` to SSO

<details><summary>Answer</summary>

**B.** Runtime calls need a private path.
- A: affects object history only.
- C: SageMaker endpoints are invoked through the service API, not assigned public IPs.
- D: authentication mode does not fix network reachability.
</details>

### Q2
A team changes the embedding model to one with a different vector dimension. What must happen?

A. Only update the IAM role
B. Increase chunk overlap
C. Switch the data source to a new prefix
D. Create a compatible new index and knowledge base configuration, then re-ingest

<details><summary>Answer</summary>

**D.** Dimensions are fixed per index and vectors from different models are not comparable.
- A: permissions are necessary but insufficient.
- B: affects chunking, not dimension.
- C: old index is still incompatible.
</details>

### Q3
Operators must review exactly which resources will be replaced before updating a production CloudFormation stack. What should they use?

A. A change set
B. Drift detection
C. Stack outputs
D. A StackSet

<details><summary>Answer</summary>

**A.** Change sets show proposed actions including replacement.
- B: compares deployed resources with the current template, not a proposed one.
- C: exposes values.
- D: deploys across accounts and Regions.
</details>

### Q4
Which **TWO** settings are required to encrypt a data bucket with a customer managed key and let a knowledge base read it?

A. Default bucket encryption referencing the KMS key
B. Public read access
C. `kms:Decrypt` permission for the knowledge base role, allowed by the key policy
D. An S3 website configuration
E. A NAT gateway

<details><summary>Answer</summary>

**A and C.** One encrypts new objects; the other permits decryption.
- B: violates security and is unnecessary.
- D: unrelated.
- E: Bedrock reads S3 as a service, not through your NAT.
</details>

### Q5
Several engineers run Terraform against the same ML platform. What best prevents conflicting state changes?

A. Commit the state file to Git
B. Give each engineer a separate local state file
C. Use an encrypted remote backend with state locking
D. Skip `plan` to shorten runs

<details><summary>Answer</summary>

**C.** Shared locked state serializes changes and protects contents.
- A: exposes secrets and merges poorly.
- B: produces divergent views and duplicate resources.
- D: removes review and does not coordinate state.
</details>
