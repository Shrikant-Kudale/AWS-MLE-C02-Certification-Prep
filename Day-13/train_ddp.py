"""Resumable PyTorch training script for single-node or multi-node DDP on SageMaker.

Uses synthetic regression data so the lab needs no dataset. Launched by torchrun
when the estimator enables torch_distributed; also runs as a single process.
"""
import argparse
import os

import torch
import torch.distributed as dist
from torch import nn
from torch.nn.parallel import DistributedDataParallel
from torch.utils.data import DataLoader, TensorDataset
from torch.utils.data.distributed import DistributedSampler


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=64, help="Per-device batch size")
    parser.add_argument("--learning-rate", type=float, default=1e-3)
    parser.add_argument("--samples", type=int, default=50000)
    parser.add_argument("--checkpoint-dir", default="/opt/ml/checkpoints")
    parser.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    return parser.parse_args()


def setup():
    world_size = int(os.environ.get("WORLD_SIZE", "1"))
    local_rank = int(os.environ.get("LOCAL_RANK", "0"))
    use_gpu = torch.cuda.is_available()
    if world_size > 1:
        dist.init_process_group(backend="nccl" if use_gpu else "gloo")
    if use_gpu:
        torch.cuda.set_device(local_rank)
    device = torch.device(f"cuda:{local_rank}" if use_gpu else "cpu")
    rank = dist.get_rank() if world_size > 1 else 0
    return device, rank, world_size, local_rank


def main():
    args = parse_args()
    device, rank, world_size, local_rank = setup()

    torch.manual_seed(42)
    features = torch.randn(args.samples, 32)
    targets = features @ torch.linspace(-1, 1, 32).unsqueeze(1) + 0.1 * torch.randn(args.samples, 1)
    dataset = TensorDataset(features, targets)
    sampler = DistributedSampler(dataset) if world_size > 1 else None
    loader = DataLoader(dataset, batch_size=args.batch_size, sampler=sampler,
                        shuffle=sampler is None, num_workers=2, pin_memory=device.type == "cuda")

    model = nn.Sequential(nn.Linear(32, 128), nn.ReLU(), nn.Linear(128, 1)).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)

    os.makedirs(args.checkpoint_dir, exist_ok=True)
    checkpoint_path = os.path.join(args.checkpoint_dir, "latest.pt")
    start_epoch = 0
    # Every node receives the checkpoint prefix from S3, so all ranks can load it.
    if os.path.exists(checkpoint_path):
        state = torch.load(checkpoint_path, map_location=device)
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        start_epoch = state["epoch"] + 1
        if rank == 0:
            print(f"Resuming from epoch {start_epoch}", flush=True)

    train_model = model
    if world_size > 1:
        ids = [local_rank] if device.type == "cuda" else None
        train_model = DistributedDataParallel(model, device_ids=ids)

    loss_fn = nn.MSELoss()
    for epoch in range(start_epoch, args.epochs):
        if sampler is not None:
            sampler.set_epoch(epoch)
        train_model.train()
        total, batches = 0.0, 0
        for inputs, labels in loader:
            inputs, labels = inputs.to(device), labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(train_model(inputs), labels)
            loss.backward()
            optimizer.step()
            total += loss.item()
            batches += 1
        scheduler.step()
        summary = torch.tensor([total, batches], device=device)
        if world_size > 1:
            dist.all_reduce(summary)
        if rank == 0:
            print(f"epoch={epoch} train_loss={summary[0].item() / summary[1].item():.6f}", flush=True)
            temporary = checkpoint_path + ".tmp"
            torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                        "scheduler": scheduler.state_dict(), "epoch": epoch}, temporary)
            # Atomic rename avoids leaving a half-written checkpoint after interruption.
            os.replace(temporary, checkpoint_path)
        if world_size > 1:
            dist.barrier()

    if rank == 0:
        os.makedirs(args.model_dir, exist_ok=True)
        torch.save(model.state_dict(), os.path.join(args.model_dir, "model.pt"))
    if world_size > 1:
        dist.destroy_process_group()


if __name__ == "__main__":
    main()
