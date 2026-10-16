"""Compute BLEU, ROUGE and optionally BERTScore for prediction/reference pairs.

Input JSON Lines: {"prediction": "...", "reference": "..."}.
Requires sacrebleu, rouge-score and, for --bertscore, bert-score.
"""
import argparse
import json

import sacrebleu
from rouge_score import rouge_scorer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jsonl", required=True)
    parser.add_argument("--bertscore", action="store_true")
    parser.add_argument("--language", default="en")
    args = parser.parse_args()

    with open(args.jsonl, encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    if not rows:
        raise SystemExit("Input file has no rows")
    predictions = [row["prediction"] for row in rows]
    references = [row["reference"] for row in rows]

    # sacrebleu expects a list of reference streams; one stream here. Score is 0-100.
    bleu = sacrebleu.corpus_bleu(predictions, [references])
    scorer = rouge_scorer.RougeScorer(["rouge1", "rouge2", "rougeL"], use_stemmer=True)
    totals = {"rouge1": 0.0, "rouge2": 0.0, "rougeL": 0.0}
    for prediction, reference in zip(predictions, references):
        scores = scorer.score(reference, prediction)
        for name in totals:
            totals[name] += scores[name].fmeasure

    report = {
        "rows": len(rows),
        "bleu": bleu.score,
        **{f"{name}_f": total / len(rows) for name, total in totals.items()},
    }
    if args.bertscore:
        from bert_score import score as bert_score

        precision, recall, f1 = bert_score(predictions, references, lang=args.language)
        report["bertscore_precision"] = precision.mean().item()
        report["bertscore_recall"] = recall.mean().item()
        report["bertscore_f1"] = f1.mean().item()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
