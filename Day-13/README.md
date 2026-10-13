# Day 13 - Distributed Training, Managed Spot and Accelerator Selection

**Curriculum date:** 2026-10-13 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.2:** Train, fine-tune and customize models

## Objectives

- Pick data parallelism, model parallelism or neither.
- Configure Managed Spot Training with checkpoints and `MaxWaitTimeInSeconds`.
- Compare `ml.g5`, `ml.p4d`, `ml.p5` and `ml.trn1`.

## Architecture guide

```mermaid
flowchart LR
  S3D[(Training data S3)] --> J[SageMaker training job]
  subgraph J2[Cluster]
    N0[Node 0: GPU ranks] <-- collectives over NCCL / EFA --> N1[Node 1: GPU ranks]
  end
  J --> J2
  J2 <--> CK[/opt/ml/checkpoints] <--> S3C[(Checkpoint S3 URI)]
  J2 --> M[(Model artifacts S3)]
  SP[Spot interruption] -. restart and restore .-> J2
```

## Parallelism decision table

| Situation | Strategy | Mechanics |
|---|---|---|
| Fits on one GPU, fast enough | Single GPU | Cheapest and simplest |
| Fits on one GPU, too slow | Data parallelism (PyTorch DDP or SageMaker data parallel library) | Each GPU holds a full replica, takes a data shard, gradients are all-reduced |
| Weights, gradients or optimizer state exceed one GPU | Sharded data parallelism (FSDP) | Parameters and optimizer state are partitioned across replicas |
| Layers or tensors too large | Tensor or pipeline model parallelism (SageMaker model parallel library) | Splits work within or across layers |
| Both too big and too slow | Hybrid | Combine the above |
| Memory slightly short | Mixed precision, gradient accumulation, activation checkpointing, LoRA | Try before adding nodes |

Scaling rules: global batch = per-device batch x world size; adjust learning rate and warmup when it grows. Prefer one larger multi-GPU node before several small ones, since inter-node communication is slower. Pipeline parallelism without micro-batching leaves GPUs idle.

SDK settings: `distribution={"torch_distributed": {"enabled": True}}` launches with torchrun; `distribution={"smdistributed": {"dataparallel": {"enabled": True}}}` enables the SageMaker library on supported instance types and framework versions.

## Instance comparison

| Family | Accelerator | Typical use | Notes |
|---|---|---|---|
| `ml.g5` | NVIDIA A10G | Fine-tuning small and mid models, QLoRA, inference | Cost-effective; 24 GB per GPU |
| `ml.p4d` | 8 x NVIDIA A100 | Large distributed training | EFA networking |
| `ml.p5` | NVIDIA H100 (P5e/P5en use H200) | Foundation-model scale | Capacity planning needed |
| `ml.trn1` | AWS Trainium | Price-performance for supported architectures | Requires the AWS Neuron SDK and compatible code and containers |

Newer P6 and Trn2-class options exist in some regions. For scarce capacity, consider SageMaker training plans or HyperPod, and check quotas before submitting.

## Managed Spot Training

| API parameter | SDK v2 argument | Meaning |
|---|---|---|
| `EnableManagedSpotTraining` | `use_spot_instances=True` | Use spare capacity |
| `StoppingCondition.MaxRuntimeInSeconds` | `max_run` | Cap on training time |
| `StoppingCondition.MaxWaitTimeInSeconds` | `max_wait` | Cap on total time including waiting for Spot; must be at least `max_run` |
| `CheckpointConfig.S3Uri` | `checkpoint_s3_uri` | Synced with `/opt/ml/checkpoints` |

Savings = (1 - `BillableTimeInSeconds` / `TrainingTimeInSeconds`) x 100. Your code must load the newest checkpoint at start; configuring S3 sync alone does not resume anything. Built-in algorithms that do not checkpoint are limited to a one-hour `MaxWaitTimeInSeconds`. Managed warm pools cannot be combined with Spot.

## Reliability and data

- `max_retry_attempts` retries internal server errors; SageMaker HyperPod adds node health monitoring and auto-resume for long cluster jobs.
- In multi-node jobs, one rank writes shared checkpoints (sharded methods write per-rank shards, so every node syncs).
- `FastFile` input streams from S3. Configuring EFS or FSx loading is **de-emphasized in C02**.
- Watch GPU utilization: low values often mean a data pipeline bottleneck, not a need for more GPUs.

## Exam traps

1. Data parallelism does not reduce per-GPU model memory (plain DDP replicates it).
2. `max_wait` smaller than `max_run` is rejected.
3. Spot without checkpoints restarts from zero.
4. Trainium is not a drop-in CUDA GPU.
5. More instances can slow a small model because communication dominates.
6. Saving only model weights loses optimizer, scheduler and epoch state.

## Enterprise use case

A research group fine-tunes a document classifier nightly on `ml.g5` Spot instances with checkpoints every epoch, and reserves `ml.p5` capacity through a training plan for quarterly pretraining that uses FSDP. KMS encrypts artifacts, and jobs run in private subnets with inter-container traffic encryption where policy requires it.

## Lab

Files: `train_ddp.py` (resumable DDP script on synthetic data) and `launch_training.py`.

```bash
python launch_training.py launch --region <r> --role-arn <arn> --output-s3 s3://<b>/out/ \
  --checkpoint-s3 s3://<b>/ckpt/run1/ --framework-version <pytorch-dlc-version> --py-version <py> \
  --instance-type ml.g5.xlarge --instance-count 1 --spot --max-run 3600 --max-wait 7200 --wait
python launch_training.py savings --region <r> --job-name <name>
```

Use a `--checkpoint-s3` prefix unique to each experiment so a new run does not resume old state. Pick a framework version and Python version listed for current AWS Deep Learning Containers.

## Cost and cleanup

GPU instances are expensive. Start with one small instance and short `--max-run`. Stop with `launch_training.py stop`, then delete checkpoint and output prefixes. Check that no warm pool or training plan remains.

## Scenario questions

### Q1
A model and optimizer state no longer fit in one GPU's memory, even with mixed precision. Which approach addresses this?

- A. Plain data parallelism with more replicas
- B. Larger global batch size
- C. Sharded or model parallelism that partitions parameters and optimizer state
- D. Managed Spot Training

<details><summary>Answer</summary>

**Correct: C.** Partitioning reduces what each GPU must hold.
- A is wrong: every replica still holds the whole model.
- B is wrong: it raises memory demand.
- D is wrong: it changes pricing, not memory.
</details>

### Q2
A Spot training job is interrupted and restarts from epoch 0, although `checkpoint_s3_uri` is set. What is the most likely cause?

- A. The script does not save to or restore from `/opt/ml/checkpoints`
- B. Spot jobs cannot use S3
- C. `max_wait` is larger than `max_run`
- D. The output path is encrypted

<details><summary>Answer</summary>

**Correct: A.** SageMaker syncs the directory; the code must write and reload checkpoints.
- B is wrong: checkpointing to S3 is the designed mechanism.
- C is wrong: that is the required relationship.
- D is wrong: encryption with correct permissions does not reset training.
</details>

### Q3
A job has `max_run=7200` and may wait up to three hours for Spot capacity in addition to training. Which setting is appropriate?

- A. `max_wait=3600`
- B. `max_wait=7200` only if no waiting is expected
- C. Remove `max_run`
- D. `max_wait=18000`

<details><summary>Answer</summary>

**Correct: D.** Total allowance is 7200 training plus 10800 waiting.
- A is wrong: it is below `max_run` and invalid.
- B is wrong: it leaves no time for waiting, which the requirement includes.
- C is wrong: it does not provide the waiting allowance and weakens cost control.
</details>

### Q4
GPU utilization on a four-node job is 25% and logs show long waits for batches. What should be done first?

- A. Add four more nodes
- B. Optimize data loading: workers, sharding, file format and streaming input mode
- C. Switch to model parallelism
- D. Increase checkpoint frequency

<details><summary>Answer</summary>

**Correct: B.** The GPUs are starved by the input pipeline.
- A is wrong: more GPUs worsen starvation and cost.
- C is wrong: memory is not the issue.
- D is wrong: more checkpoint I/O adds delay.
</details>

### Q5 (Select TWO)
A team wants to move supported PyTorch training to `ml.trn1` for price-performance. What must they do?

- A. Use Neuron-compatible containers and code paths
- B. Install CUDA drivers for Trainium
- C. Verify that model operators and distributed method are supported, and benchmark
- D. Switch to a SageMaker built-in XGBoost image
- E. Disable checkpointing

<details><summary>Answer</summary>

**Correct: A and C.** Trainium uses the Neuron SDK, and support and cost must be validated.
- B is wrong: CUDA applies to NVIDIA GPUs.
- D is wrong: it is a different algorithm.
- E is wrong: checkpointing remains important.
</details>
