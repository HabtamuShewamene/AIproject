"""Stage-C domain adaptation fine-tuning on top of Stage-B bert_sentiment.

Safely backs up the existing Stage-B weights to models/bert_sentiment_stage_b/
on first run, trains on the class-balanced, leak-free Stage-C dataset with
dynamic padding, label smoothing, and cosine learning rate decay, then
evaluates on BOTH:
  - Stage-C validation split (data/processed/stage_c_val.csv)
  - Full held-out TweetEval test split (data/processed/test.csv, optional/default)
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd
from datasets import Dataset
from sklearn.metrics import accuracy_score, classification_report, precision_recall_fscore_support

from src.download_tweet_eval import BASE_DIR, LABEL_NAMES

DATA_DIR = BASE_DIR / "data" / "processed"
RESULTS_DIR = BASE_DIR / "results"
MODEL_DIR = BASE_DIR / "models" / "bert_sentiment"
STAGE_B_BACKUP_DIR = BASE_DIR / "models" / "bert_sentiment_stage_b"
STAGE_C_TMP_DIR = BASE_DIR / "models" / "stage_c_candidate"
METRICS_PATH = RESULTS_DIR / "stage_c_training_metrics.json"
MAX_LENGTH = 96
SEED = 42


def backup_stage_b(source_dir: Path = MODEL_DIR, backup_dir: Path = STAGE_B_BACKUP_DIR) -> Path:
    """Create a clean backup of Stage-B weights if not already preserved."""
    if backup_dir.is_dir() and (backup_dir / "model.safetensors").is_file():
        return backup_dir
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Missing Stage-B model directory at {source_dir}")
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    shutil.copytree(source_dir, backup_dir)
    return backup_dir


def load_stage_c_split(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}. Run `python -m src.prepare_stage_c` first.")
    df = pd.read_csv(path)
    if set(df.columns) != {"text", "label"}:
        raise ValueError(f"{path} must contain exactly 'text' and 'label' columns.")
    df["text"] = df["text"].astype(str)
    df["label"] = df["label"].astype(int)
    return df


def tokenize_frame(frame: pd.DataFrame, tokenizer, max_length: int = MAX_LENGTH) -> Dataset:
    ds = Dataset.from_pandas(frame, preserve_index=False)
    ds = ds.map(
        lambda batch: tokenizer(batch["text"], truncation=True, max_length=max_length),
        batched=True,
    )
    ds = ds.remove_columns(["text"])
    return ds


def compute_metrics(prediction) -> Dict[str, float]:
    labels = prediction.label_ids
    preds = np.asarray(prediction.predictions).argmax(-1)
    prec, rec, f1, _ = precision_recall_fscore_support(
        labels, preds, labels=sorted(LABEL_NAMES), average="macro", zero_division=0
    )
    return {
        "accuracy": float(accuracy_score(labels, preds)),
        "precision_macro": float(prec),
        "recall_macro": float(rec),
        "f1_macro": float(f1),
    }


def run_stage_c(
    epochs: int = 2,
    learning_rate: float = 1.3e-5,
    batch_size: int = 16,
    eval_tweeteval_test: bool = True,
) -> dict:
    import torch
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
        DataCollatorWithPadding,
        Trainer,
        TrainingArguments,
    )

    stage_b_source = backup_stage_b()
    train_df = load_stage_c_split(DATA_DIR / "stage_c_train.csv")
    val_df = load_stage_c_split(DATA_DIR / "stage_c_val.csv")

    tokenizer = AutoTokenizer.from_pretrained(str(stage_b_source))
    model = AutoModelForSequenceClassification.from_pretrained(str(stage_b_source))

    train_ds = tokenize_frame(train_df, tokenizer)
    val_ds = tokenize_frame(val_df, tokenizer)
    collator = DataCollatorWithPadding(tokenizer=tokenizer)

    if STAGE_C_TMP_DIR.exists():
        shutil.rmtree(STAGE_C_TMP_DIR)

    use_cuda = torch.cuda.is_available()
    args = TrainingArguments(
        output_dir=str(STAGE_C_TMP_DIR),
        eval_strategy="epoch",
        save_strategy="epoch",
        learning_rate=learning_rate,
        lr_scheduler_type="cosine",
        warmup_steps=30,
        per_device_train_batch_size=batch_size,
        per_device_eval_batch_size=64,
        num_train_epochs=epochs,
        weight_decay=0.01,
        label_smoothing_factor=0.05,
        load_best_model_at_end=True,
        metric_for_best_model="f1_macro",
        greater_is_better=True,
        save_total_limit=1,
        fp16=use_cuda,
        logging_steps=25,
        seed=SEED,
        data_seed=SEED,
        report_to="none",
        run_name="stage-c-enterprise-domain-adaptation",
    )

    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        processing_class=tokenizer,
        data_collator=collator,
        compute_metrics=compute_metrics,
    )

    trainer.train()

    # Evaluate on held-out Stage-C validation split
    val_out = trainer.predict(val_ds)
    val_preds = val_out.predictions.argmax(-1)
    report: dict = {
        "base_checkpoint": str(stage_b_source),
        "epochs": epochs,
        "learning_rate": learning_rate,
        "train_rows": len(train_df),
        "val_rows": len(val_df),
        "stage_c_val": classification_report(
            val_out.label_ids,
            val_preds,
            labels=sorted(LABEL_NAMES),
            target_names=[LABEL_NAMES[i] for i in sorted(LABEL_NAMES)],
            output_dict=True,
            zero_division=0,
        ),
    }

    # Evaluate on held-out TweetEval test set (12,284 tweets) to confirm non-regression
    tweeteval_test_path = DATA_DIR / "test.csv"
    if eval_tweeteval_test and tweeteval_test_path.is_file():
        te_test_df = load_stage_c_split(tweeteval_test_path)
        te_test_ds = tokenize_frame(te_test_df, tokenizer, max_length=MAX_LENGTH)
        te_out = trainer.predict(te_test_ds)
        te_preds = te_out.predictions.argmax(-1)
        report["tweet_eval_test"] = classification_report(
            te_out.label_ids,
            te_preds,
            labels=sorted(LABEL_NAMES),
            target_names=[LABEL_NAMES[i] for i in sorted(LABEL_NAMES)],
            output_dict=True,
            zero_division=0,
        )

    # Save promoted model cleanly to MODEL_DIR and remove temp checkpoints
    if MODEL_DIR.exists():
        shutil.rmtree(MODEL_DIR)
    trainer.save_model(str(MODEL_DIR))
    tokenizer.save_pretrained(str(MODEL_DIR))
    if STAGE_C_TMP_DIR.exists():
        shutil.rmtree(STAGE_C_TMP_DIR, ignore_errors=True)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    METRICS_PATH.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Stage-C enterprise domain adaptation.")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--lr", type=float, default=1.3e-5)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--skip-tweeteval-test", action="store_true")
    args = parser.parse_args()

    report = run_stage_c(
        epochs=args.epochs,
        learning_rate=args.lr,
        batch_size=args.batch_size,
        eval_tweeteval_test=not args.skip_tweeteval_test,
    )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
