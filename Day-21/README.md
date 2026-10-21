# Day 21: Safe Deployment Strategies

**Curriculum date:** 2026-10-21 (schedule label)
**Domain:** 3 - Deployment and orchestration | **Task:** 3.2 Provision resources; supports 3.3 CI/CD deployment strategies

## Architecture guide

```
update_endpoint(new config, DeploymentConfig)
        |
Blue fleet (old) ------ 100% ----> traffic shift ----> 0% --> terminated after TerminationWait
Green fleet (new) ----- 0% ------> ALL_AT_ONCE | CANARY | LINEAR
        |
CloudWatch alarms watched during the baking periods -- ALARM --> traffic returns to blue
```

**Blue/green** guardrails provision a new fleet, then move traffic:

- **All at once:** one shift, then one baking period.
- **Canary:** a small first portion (at most 50% of capacity), bake, then the remainder.
- **Linear:** equal steps (each 10% to 50%), baking after every step.

`AutoRollbackConfiguration` lists existing CloudWatch alarms. Alarms act only if they receive data during the baking window, so set `WaitIntervalInSeconds` longer than the alarm's period times evaluation periods, and make sure the canary gets real traffic.

**Rolling** deployments (`RollingUpdatePolicy`) update the fleet in batches and need less spare capacity. They are not supported for serverless or multi-variant endpoints. Guardrails also exclude Marketplace containers and Inf1 instances; unsupported endpoints fall back to all-at-once blue/green without a final bake. Keep the same variant name in the old and new configuration.

**Production variants** put two or more models behind one endpoint with weights for **A/B testing**. `TargetVariant` forces a specific variant. `update_endpoint_weights_and_capacities` changes weights without a new configuration.

**Shadow testing** copies a sample of requests to a shadow variant. Callers receive only the production response; shadow responses and metrics are recorded for comparison. Configure with `ShadowProductionVariants`, or with a managed shadow test (`CreateInferenceExperiment`, type `ShadowMode`) that adds a console comparison and promotion.

## Decision table

| Goal | Strategy | Customer exposure to new model | Extra capacity |
|---|---|---|---|
| Fastest cutover with rollback | Blue/green all-at-once | All, immediately | Full second fleet |
| Limit blast radius, two stages | Blue/green canary | Small, then all | Full second fleet |
| Gradual ramp | Blue/green linear | Increasing steps | Full second fleet |
| Constrained GPU capacity | Rolling | Batch by batch | One batch |
| Compare business outcomes | A/B production variants | By weight | Per variant |
| Validate with zero response impact | Shadow test | None | Shadow fleet |

## Exam traps

1. Shadow testing cannot measure how users react to new predictions, because users never see them.
2. A/B testing exposes users; use it for business metrics such as conversion.
3. Rollback alarms are your choice. A latency alarm will not catch a model that is fast but wrong; publish business or quality metrics too.
4. `ModelLatency` is in **microseconds**; `OverheadLatency` is separate.
5. `Invocation4XXErrors` often reflects bad client input; 5XX reflects server or model failure.
6. Variant weights are relative, not required to sum to 1 or 100.
7. During blue/green you need quota for both fleets.

## Enterprise use case

A lender replaces a credit model. Week one runs a shadow test to compare score distributions and latency on live inputs. After risk approval, the team runs a linear blue/green update with alarms on 5XX errors, p99 latency and a custom approval-rate metric. A marketing ranking model at the same company uses weighted variants for a two-week A/B test.

## Lab

Prerequisite: two SageMaker models (see Day 17).

1. `python safe_deploy.py create --region R --model m1`
2. `python safe_deploy.py blue-green --region R --model m2 --suffix v2 --strategy CANARY --step-percent 25`; send traffic with `invoke --payload "1,2,3"` in another terminal.
3. `ab-test --model m2 --challenger-model m1 --suffix v3`, then `shift --challenger-percent 50`.
4. `shadow --model m2 --challenger-model m1 --suffix v4 --capture-s3 s3://B/capture/`
5. To see rollback, deploy a model whose container returns errors, or temporarily force an alarm with `aws cloudwatch set-alarm-state`.
6. `python safe_deploy.py cleanup --region R`

**Cost warning:** default settings use four instances, doubled during blue/green, plus shadow instances. Reduce `--instance-count` for a lab and run cleanup. Captured data in S3 remains.

## Practice questions

### Q1
A team must evaluate a new model on live production requests with no effect on responses to users. What should it use?

A. Canary deployment
B. A/B test with 5% weight
C. Linear deployment
D. Shadow test

<details><summary>Answer</summary>

**D.** Requests are mirrored and only production answers return.
- A: canary users receive new-model responses.
- B: 5% of users are affected.
- C: progressively exposes all users.
</details>

### Q2
Traffic should move to a new fleet in increments of 20% with a health check after each, rolling back automatically on errors. Which configuration?

A. `LINEAR` routing with `LinearStepSize` 20 percent and rollback alarms
B. `ALL_AT_ONCE` with data capture
C. Two variants changed manually each hour
D. `CANARY` with a 100% canary

<details><summary>Answer</summary>

**A.** Linear shifting with alarms is exactly this.
- B: single shift.
- C: manual and has no automatic rollback.
- D: canary size is limited to 50% and is two-stage.
</details>

### Q3
A canary deployment completed although the new model returned many errors. The alarm uses a 5-minute period and three evaluation periods; the wait interval is 60 seconds. What is wrong?

A. Canary does not support alarms
B. The baking period is too short for the alarm to enter ALARM
C. Termination wait must be zero
D. 5XX errors are not published

<details><summary>Answer</summary>

**B.** The alarm needs about 15 minutes of data.
- A: canary supports auto rollback.
- C: would remove the old fleet sooner and not help evaluation.
- D: endpoint invocation errors are standard metrics.
</details>

### Q4
Marketing wants to know which of two recommenders produces more purchases. Select **TWO** actions.

A. Host both as weighted production variants
B. Use a shadow test and measure purchases from shadow predictions
C. Log which variant served each user and join to purchase outcomes
D. Use batch transform on last year's data only
E. Replace the model all at once and compare to memory

<details><summary>Answer</summary>

**A and C.** Real exposure plus attribution gives a valid comparison.
- B: users never see shadow predictions.
- D: offline data cannot show live behavior.
- E: no concurrent control.
</details>

### Q5
A large GPU endpoint cannot get quota for a second full fleet but needs gradual updates with rollback. Which option?

A. Blue/green all-at-once
B. Shadow testing
C. Rolling deployment with a small maximum batch size
D. Blue/green canary

<details><summary>Answer</summary>

**C.** Rolling updates add only one batch of extra capacity at a time.
- A: needs a full second fleet.
- B: adds capacity and does not update production.
- D: still provisions a full green fleet.
</details>
