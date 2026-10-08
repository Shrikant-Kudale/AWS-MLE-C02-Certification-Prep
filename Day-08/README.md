# Day 08: Bias, Class Imbalance and GenAI Data Integrity

**Curriculum date:** 2026-10-08 (schedule label)
**Domain 1:** Data Preparation for ML and AI (28%)
**Task 1.3:** Validate data quality and manage bias

## Availability note

SageMaker Clarify is closed to new customers from 2026-07-30; existing customers can continue. The metric concepts remain relevant to the exam, so the script here computes them with pandas.

## Architecture guide

```text
Raw data (S3) -> split -> pre-training bias report (train) -> rebalance TRAIN only -> train
FM tuning JSONL -> schema/duplicate/leak checks -> guardrail screening -> approved set
```

## Pre-training bias metrics

For an advantaged facet *a* and a disadvantaged facet *d*:

- **Class imbalance:** CI = (n_a - n_d) / (n_a + n_d). Range -1 to +1. It measures **representation**, not outcomes.
- **Difference in proportions of labels:** DPL = q_a - q_d, where q is the share of positive labels in a facet. It measures **label outcomes** before any model exists.

Other pre-training metrics include KL and Jensen-Shannon divergence, Lp-norm, total variation distance and conditional demographic disparity.

## Treating imbalance

| Technique | Use when | Watch for |
|---|---|---|
| Class weights / `scale_pos_weight` | Model supports weighting | Probabilities may need calibration |
| Random oversampling | Few minority rows | Overfitting on copies |
| SMOTE | Numeric features, minority has local structure | Unrealistic points; not for raw categoricals |
| Undersampling | Very large majority | Loses information |
| Targeted collection / augmentation | Group is under-represented | Cost; synthetic quality |
| Threshold tuning, PR-AUC | Evaluation and decision stage | Does not change data |

Resample **after** the split and only the training portion.

## Multimodal distributions

Slice every modality by the same attributes: for images, class, lighting, device and demographic coverage; for text, language, length, source and topic; for numeric data, ranges and missingness. Then compare CI and DPL per slice and fill gaps by collection or augmentation.

## Training data integrity for foundation models

| Check | Catches |
|---|---|
| Schema (non-empty prompt and completion) | Broken records |
| Exact and normalized duplicates | Memorization, inflated scores |
| Same prompt with different answers | Contradictory supervision |
| Train/validation overlap | Leakage |
| PII detection | Privacy exposure |
| `ApplyGuardrail` screening | Unsafe or disallowed content |
| Human sampling | Factual errors automation misses |

## Service decision table

| Need | Option |
|---|---|
| Tabular bias metrics for a new account | pandas or open-source fairness library |
| Existing Clarify customer | Clarify processing job |
| Screen text without invoking a model | Bedrock `ApplyGuardrail` |
| Find PII in S3 at scale | Amazon Macie |
| Detect PII inside text records | Amazon Comprehend |

## Exam traps

- CI near zero does not mean DPL is near zero.
- Removing the sensitive column does not remove proxy variables.
- SMOTE before splitting leaks information into the test set.
- Accuracy hides minority-class failure.
- Safety screening does not prove factual correctness.

## Enterprise use case

A lender finds that one applicant group is 12% of rows and has a much lower approval label rate. It investigates how labels were produced, collects more records, applies class weights, and blocks release until post-training disparity is within an agreed range. Its assistant tuning data passes duplicate, PII and guardrail checks first.

## Lab and cleanup

1. `python bias_report.py --csv train.csv --label approved --facet group --disadvantaged d`
2. Add `--oversample-out balanced.csv` to write a randomly oversampled training file.
3. `python validate_pairs.py --train train.jsonl --validation val.jsonl --region R --guardrail-id ID --guardrail-version 1`

Records use `{"prompt": "...", "completion": "..."}`. Guardrail calls are billable; omit the guardrail arguments for local checks only. Delete any test guardrail afterwards.

## Scenario questions

### Q1
A dataset has 800 rows for group a and 200 for group d. What is CI?

A. 0.25  B. 0.60  C. -0.60  D. 4.0

<details><summary>Answer</summary>

**B.** (800 - 200) / 1000 = 0.60.
A is 200/800. C reverses the subtraction. D is the ratio of counts.
</details>

### Q2
Both groups have equal row counts, but 60% of group a and 30% of group d have positive labels. Which statement is correct?

A. CI is 0.30 and DPL is 0
B. Both are 0
C. DPL cannot be computed before training
D. CI is 0 and DPL is 0.30

<details><summary>Answer</summary>

**D.** Representation is equal, while label proportions differ by 0.60 - 0.30.
A swaps the metrics. B ignores the label gap. C is wrong because DPL uses only labels and facets.
</details>

### Q3
Where should SMOTE be applied?

A. Only to the training fold, after splitting
B. To the full dataset before splitting
C. Only to the test set
D. To training and test sets separately

<details><summary>Answer</summary>

**A.** Evaluation data must reflect reality and stay independent.
B leaks synthetic neighbors. C and D distort evaluation.
</details>

### Q4 (choose TWO)
Which checks protect a fine-tuning dataset from misleading validation scores?

A. Increasing the learning rate
B. Converting JSONL to CSV
C. Removing prompts shared between training and validation
D. Deduplicating normalized training pairs
E. Using a larger instance

<details><summary>Answer</summary>

**C and D.** They remove leakage and duplicated influence.
A and E are training settings. B changes format only.
</details>

### Q5
A team must screen thousands of candidate training records against its content policy without generating model responses. What fits?

A. Invoke a large model and read its replies
B. AWS Config rules
C. Call `ApplyGuardrail` on each record
D. S3 Block Public Access

<details><summary>Answer</summary>

**C.** The API evaluates supplied text against a guardrail independently of model invocation.
A is costly and indirect. B checks resource configuration. D controls access, not content.
</details>
