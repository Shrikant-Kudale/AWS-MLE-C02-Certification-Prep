"""Train a QLoRA adapter for a causal language model (single GPU).

Training file: JSON Lines with "prompt" and "completion". Requires torch,
transformers, peft, bitsandbytes, accelerate and datasets. Runs locally or as a
SageMaker script-mode entry point.
"""
import argparse

import torch
from datasets import load_dataset
from peft import LoraConfig, TaskType, get_peft_model, prepare_model_for_kbit_training
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    Trainer,
    TrainingArguments,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-model", required=True)
    parser.add_argument("--train-file", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--alpha", type=int, default=32)
    parser.add_argument("--target-modules", default="all-linear",
                        help="'all-linear' or comma-separated module names")
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--epochs", type=float, default=2)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    args = parser.parse_args()

    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    use_bf16 = torch.cuda.is_bf16_supported()
    compute_dtype = torch.bfloat16 if use_bf16 else torch.float16
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=compute_dtype,
        ),
        device_map={"": 0},
    )
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model)

    targets = args.target_modules
    if targets != "all-linear":
        targets = [name.strip() for name in targets.split(",")]
    model = get_peft_model(model, LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=args.rank,
        lora_alpha=args.alpha,
        lora_dropout=0.05,
        bias="none",
        target_modules=targets,
    ))
    model.print_trainable_parameters()

    def tokenize(row):
        prompt_ids = tokenizer(row["prompt"] + "\n", add_special_tokens=True)["input_ids"]
        answer_ids = tokenizer(row["completion"], add_special_tokens=False)["input_ids"]
        answer_ids = answer_ids + [tokenizer.eos_token_id]
        input_ids = (prompt_ids + answer_ids)[: args.max_length]
        # Mask the prompt so loss is computed only on the completion.
        labels = ([-100] * len(prompt_ids) + answer_ids)[: args.max_length]
        return {"input_ids": input_ids, "labels": labels}

    raw = load_dataset("json", data_files=args.train_file, split="train")
    data = raw.map(tokenize, remove_columns=raw.column_names)
    data = data.filter(lambda row: any(label != -100 for label in row["labels"]))
    if len(data) == 0:
        raise SystemExit("No usable examples; increase --max-length or check the data")

    def collate(rows):
        width = max(len(r["input_ids"]) for r in rows)

        def pad(values, fill):
            return torch.tensor([v + [fill] * (width - len(v)) for v in values])

        return {
            "input_ids": pad([r["input_ids"] for r in rows], tokenizer.pad_token_id),
            "attention_mask": pad([[1] * len(r["input_ids"]) for r in rows], 0),
            "labels": pad([r["labels"] for r in rows], -100),
        }

    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=args.output_dir,
            num_train_epochs=args.epochs,
            per_device_train_batch_size=args.batch_size,
            gradient_accumulation_steps=4,
            learning_rate=args.learning_rate,
            bf16=use_bf16,
            fp16=not use_bf16,
            logging_steps=10,
            save_strategy="epoch",
            report_to="none",
        ),
        train_dataset=data,
        data_collator=collate,
    )
    trainer.train()
    # Saves only the adapter weights and configuration, not the base model.
    model.save_pretrained(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)


if __name__ == "__main__":
    main()
