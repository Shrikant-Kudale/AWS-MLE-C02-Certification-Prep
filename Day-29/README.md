# Day 29: Bedrock Guardrails, Responsible AI and Compliance

**Curriculum date:** 2026-10-29 (schedule label)
**Domain 4:** Operating, Monitoring, and Securing ML and AI Solutions (24%)
**Task 4.3:** Secure ML and AI workloads; implement safeguards

## Architecture guide

```text
user input ─> guardrail (INPUT) ─> model / RAG ─> guardrail (OUTPUT, grounding) ─> user
                 └──────────── blocked or masked, with trace and logs ───────────┘
```

Apply a guardrail inline (`guardrailConfig` on `converse`, or on agent and knowledge base calls) or standalone with `ApplyGuardrail`, including for models hosted outside Bedrock.

## Policy decision table

| Requirement | Policy |
|---|---|
| Hate, insults, sexual, violence, misconduct, prompt attacks | Content filters |
| Subject the application must refuse | Denied topics |
| Exact terms, profanity | Word filters |
| Names, emails, custom identifiers | Sensitive information filters (block or anonymize) |
| Unsupported or off-question answers in RAG | Contextual grounding and relevance checks |
| Verify claims against formalized business rules | Automated Reasoning checks |

Automated Reasoning checks evaluate responses against a logical policy you build and test, and report findings; your application decides how to act. Check supported Regions, languages and limits. They are not configured by this script.

## Operating guardrails

- Publish numbered versions; test `DRAFT`, then pin production to a version.
- Prompt-attack filtering applies to input; tag user input where required so system prompts are not evaluated as attacks.
- Enforce use with the IAM condition key `bedrock:GuardrailIdentifier`.
- Tune thresholds with a labeled test set and measure false positives and misses.
- Responsible AI also needs human oversight, documentation (model cards), logging and review.
- Compliance evidence: CloudTrail, AWS Config, AWS Audit Manager (check availability for new customers).

## Exam traps

- A guardrail does not replace IAM.
- Grounding checks need a grounding source and a query.
- Masking output does not remove PII already stored in source data or logs.
- Streaming modes trade latency against checking before display.

## Enterprise use case

A bank assistant blocks investment advice, anonymizes contact details, rejects low-grounding answers and records interventions for review.

## Lab, cost and cleanup

```bash
python guardrail.py create --region R --name day29-guardrail
python guardrail.py publish --region R --guardrail-id ID
python guardrail.py test --region R --guardrail-id ID --version 1 --text "My email is a@example.com"
python guardrail.py ground --region R --guardrail-id ID --version 1 --source "Refunds take 5 days." --query "How long?" --text "Refunds take 30 days."
python guardrail.py delete --region R --guardrail-id ID
```

Each evaluated text unit is billable. Delete the guardrail after the lab.

## Scenario questions

### Q1
A RAG assistant sometimes states facts absent from retrieved passages.

A. Word filters
B. Contextual grounding checks
C. A KMS key
D. A violence content filter

<details><summary>Answer</summary>

**B.** They score support by the source.
A matches terms. C encrypts. D targets harmful content.
</details>

### Q2
Emails in responses must be hidden while the rest of the answer is returned.

A. Denied topic
B. Block the whole application
C. Raise temperature
D. Sensitive information filter with anonymize action

<details><summary>Answer</summary>

**D.** It masks the entity.
A and B refuse too much. C is unrelated.
</details>

### Q3
The same safety policy must screen output from a self-hosted model.

A. Use `ApplyGuardrail`
B. Only Bedrock model access settings
C. A security group
D. Provisioned Throughput

<details><summary>Answer</summary>

**A.** It evaluates text independently of Bedrock inference.
B, C and D do not screen content.
</details>

### Q4
Developers must not invoke a model without the approved guardrail.

A. Ask them in a README
B. Enable S3 versioning
C. IAM policy requiring `bedrock:GuardrailIdentifier`
D. Add a CloudWatch dashboard

<details><summary>Answer</summary>

**C.** IAM enforces the requirement.
A is voluntary. B and D do not control invocation.
</details>

### Q5 (choose TWO)
How should guardrail changes be released safely?

A. Edit production behavior untested
B. Test the draft against labeled cases
C. Remove all logging
D. Publish a version and pin the application to it
E. Set every filter to maximum without measurement

<details><summary>Answer</summary>

**B and D.** Testing and versioning allow controlled rollout and rollback.
A and E risk regressions. C removes evidence.
</details>
