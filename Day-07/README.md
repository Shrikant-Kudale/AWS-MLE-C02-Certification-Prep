# Day 07: Data Quality Gates and Data Cleaning

**Curriculum date:** 2026-10-07 (schedule label)
**Domain:** 1, Data preparation for ML and AI
**Task:** 1.3 Validate data quality and manage bias

## Architecture guide

```
 new batch --> schema drift check --> Glue Data Quality (DQDL) --> gate
                                                                  |-- pass --> clean --> train
                                                                  +-- fail --> quarantine + alert
```

Put the gate **before** expensive or irreversible steps. A gate is only real if a failure stops the pipeline: a non-zero exit code, a failed Step Functions or Pipelines condition, or a Glue job that raises.

## DQDL essentials

AWS Glue Data Quality evaluates rules written in Data Quality Definition Language.

| Rule | Checks |
|---|---|
| `IsComplete "col"` | No missing values |
| `Completeness "col" > 0.95` | Fraction present |
| `IsUnique "col"` | All values distinct |
| `Uniqueness "col" > 0.99` | Fraction of values occurring once |
| `IsPrimaryKey "col"` | Unique and complete |
| `ColumnValues "col" in [..]` | Allowed set |
| `ColumnValues "col" between a and b` | Range; bounds are **exclusive** |
| `ColumnExists`, `ColumnDataType` | Structure |
| `RowCount`, `Mean`, `StandardDeviation` | Dataset statistics |
| `DataFreshness "col" <= 24 hours` | Timeliness |

Rules can run against Data Catalog tables (data at rest) or inside Glue ETL jobs with the `EvaluateDataQuality` transform (data in transit), where failing rows can be separated. Glue can also recommend a starting ruleset, and dynamic rules compare with historical values such as `avg(last(5))`.

## Decision table

| Need | Glue Data Quality | Deequ / PyDeequ | Custom pandas | Model Monitor |
|---|---|---|---|---|
| Managed, declarative rules on catalog data | Best | No | No | No |
| Library inside your own Spark code (EMR or elsewhere) | No | Best | No | No |
| Small data, bespoke logic | Possible | Heavy | Best | No |
| Production inference drift | Not its focus | Possible | Possible | Designed for it, now closed to new customers |

Glue Data Quality is built on the open-source Deequ library. SageMaker Model Monitor stopped accepting new customers on 2026-07-30.

## Schema drift

| Change | Typical response |
|---|---|
| New optional column | Allow and log; add deliberately to features |
| Removed or renamed column | Fail |
| Type change | Fail or explicitly cast with rejection counts |
| New category value | Warn or fail depending on encoder handling |
| Distribution shift | Investigate; consider retraining |

Controls include crawler schema change policies, the Glue Schema Registry with compatibility modes for streams, and explicit contracts such as the one in `clean_data.py`.

## Cleaning

**Deduplication:** define the business key and which row wins. Exact-match removal misses near duplicates; Glue offers the FindMatches ML transform for fuzzy matching (check its current support status). Deduplicate before splitting so copies do not cross train and test.

**Missing values:** understand why they are missing.

| Method | When | Risk |
|---|---|---|
| Drop rows | Few, random | Bias if not random |
| Median or mode | Simple baseline | Shrinks variance |
| Group-wise or model-based | Related predictors exist | Complexity, leakage |
| Missing indicator | Missingness is informative | Extra feature |

**Outliers:** detect with the interquartile range (robust), z-score (assumes roughly normal data; the outliers distort mean and deviation), modified z-score using the median absolute deviation, or Random Cut Forest. Decide per cause: fix errors, cap (winsorize), transform, or keep. In fraud detection the outliers may be the signal.

Fit imputation values and outlier bounds on **training data only**, save them, and apply the same values to validation, test and inference.

Loading data into training resources from EFS or FSx was listed under this task in C01 and is **de-emphasized in C02**.

## Exam traps

- `IsUnique` does not imply completeness; use `IsPrimaryKey` or both rules.
- `between` excludes its bounds.
- A crawler updating a schema silently is not validation.
- Imputing before splitting leaks information.
- A quality score is informative; the gate needs an explicit threshold or rule failures.

## Enterprise use case

A utility ingests meter readings from several vendors. A vendor firmware change renames a column. The contract check fails the batch, Glue rules report impossible negative readings, and the batch is quarantined before it can corrupt the demand forecast.

## Lab

Files: `ruleset.dqdl`, `glue_dq_gate.py`, `clean_data.py`. The sample schema has `customer_id`, `signup_date`, `age`, `plan`, `monthly_spend`.

1. Catalog a CSV or Parquet table with those columns (typed numeric `age` and `monthly_spend`).
2. `python glue_dq_gate.py run --ruleset-name mla-day07 --ruleset-file ruleset.dqdl --database mydb --table customers --role-arn <glue role> --region us-east-1`
3. Observe the exit code: 0 pass, 1 rule failure, 2 run error.
4. Clean locally: `python clean_data.py --input train.csv --output train_clean.csv --stats stats.json --fit`
5. Apply the same statistics: `python clean_data.py --input new.csv --output new_clean.csv --stats stats.json`
6. Cleanup: `python glue_dq_gate.py delete --ruleset-name mla-day07 --region us-east-1`, then delete the lab table and objects.

**Cost warning:** evaluation runs consume Glue DPU time, plus S3 and CloudWatch charges.

## Scenario questions

### Question 1
A column must never be null and never repeat. Which single DQDL rule expresses this?

- A. `IsComplete "id"`
- B. `IsUnique "id"`
- C. `RowCount > 0`
- D. `IsPrimaryKey "id"`

<details><summary>Answer and rationale</summary>

**Answer: D**

- A is wrong: it allows duplicates.
- B is wrong: it does not on its own express the non-null requirement.
- C is wrong: it only checks that rows exist.
- D is correct: it requires uniqueness and completeness.
</details>

### Question 2
Valid ages are 18 through 99 inclusive, integers only. Which rule is correct?

- A. `ColumnValues "age" between 17 and 100`
- B. `ColumnValues "age" between 18 and 99`
- C. `Completeness "age" between 18 and 99`
- D. `ColumnValues "age" in ["18", "99"]`

<details><summary>Answer and rationale</summary>

**Answer: A**

- A is correct: bounds are exclusive, so integers 18 to 99 pass.
- B is wrong: it rejects 18 and 99.
- C is wrong: completeness is a fraction, not an age range.
- D is wrong: it allows only two values.
</details>

### Question 3
Transaction amounts contain a few extreme legitimate values that distort the mean. Which TWO approaches are appropriate? (Select TWO.)

- A. Delete every row above the mean
- B. Replace all amounts with zero
- C. Apply a log transform
- D. Detect outliers after fitting on the test set
- E. Use median and IQR based robust scaling

<details><summary>Answer and rationale</summary>

**Answers: C, E**

- A is wrong: it discards much valid data.
- B is wrong: it destroys the signal.
- C is correct: it compresses a long tail.
- D is wrong: it leaks test information.
- E is correct: median and IQR resist extremes.
</details>

### Question 4
Bad batches occasionally reach training although a Glue Data Quality run reports failures. What is missing?

- A. More S3 storage
- B. A pipeline condition that stops downstream steps when rules fail
- C. A larger training instance
- D. A second crawler

<details><summary>Answer and rationale</summary>

**Answer: B**

- A is wrong: capacity is irrelevant.
- B is correct: results must control execution.
- C is wrong: it processes bad data faster.
- D is wrong: cataloging does not gate.
</details>

### Question 5
An engineer runs Spark on EMR and wants to embed unit tests for data in existing Scala code. Which tool fits best?

- A. Amazon Rekognition
- B. SageMaker Neo
- C. Deequ
- D. Amazon Polly

<details><summary>Answer and rationale</summary>

**Answer: C**

- A is wrong: it analyzes images and video.
- B is wrong: it optimizes models and is de-emphasized in C02.
- C is correct: Deequ is a Spark library for data quality checks.
- D is wrong: it generates speech.
</details>
