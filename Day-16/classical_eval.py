"""Cross-validated ROC-AUC / PR-AUC, post-training bias metrics and SHAP importance.

Input CSV: numeric feature columns, a 0/1 label and a group (facet) column.
The group column is excluded from model features. Requires numpy, pandas,
scikit-learn and shap.
"""
import argparse
import json

import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score
from sklearn.model_selection import StratifiedKFold, train_test_split


def ratio(numerator, denominator):
    return float(numerator / denominator) if denominator else None


def difference(a, d):
    return None if a is None or d is None else a - d


def group_stats(y, predicted):
    tp = int(((y == 1) & (predicted == 1)).sum())
    tn = int(((y == 0) & (predicted == 0)).sum())
    fp = int(((y == 0) & (predicted == 1)).sum())
    fn = int(((y == 1) & (predicted == 0)).sum())
    return {
        "positive_rate": ratio(tp + fp, len(y)),
        "recall": ratio(tp, tp + fn),
        "accuracy": ratio(tp + tn, len(y)),
        "conditional_acceptance": ratio(tp + fn, tp + fp),
        "conditional_rejection": ratio(tn + fp, tn + fn),
        "fn_fp_ratio": ratio(fn, fp),
    }


def bias_report(y, predicted, is_d):
    if is_d.all() or not is_d.any():
        raise SystemExit("Both facets need rows; check --group-column and --disadvantaged")
    a = group_stats(y[~is_d], predicted[~is_d])
    d = group_stats(y[is_d], predicted[is_d])
    di = None
    if a["positive_rate"] and d["positive_rate"] is not None:
        di = d["positive_rate"] / a["positive_rate"]
    return {
        "DPPL": difference(a["positive_rate"], d["positive_rate"]),
        "DI": di,
        "RD": difference(a["recall"], d["recall"]),
        "AD": difference(a["accuracy"], d["accuracy"]),
        "DCA": difference(a["conditional_acceptance"], d["conditional_acceptance"]),
        "DCR": difference(d["conditional_rejection"], a["conditional_rejection"]),
        "TE": difference(d["fn_fp_ratio"], a["fn_fp_ratio"]),
    }


def best_f1_threshold(y, scores):
    precision, recall, thresholds = precision_recall_curve(y, scores)
    f1 = 2 * precision[:-1] * recall[:-1] / np.clip(precision[:-1] + recall[:-1], 1e-12, None)
    return float(thresholds[int(np.argmax(f1))])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--group-column", required=True)
    parser.add_argument("--disadvantaged", required=True)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--shap-rows", type=int, default=200)
    args = parser.parse_args()

    frame = pd.read_csv(args.csv)
    y = frame[args.label].to_numpy()
    groups = frame[args.group_column].astype(str)
    features = frame.drop(columns=[args.label, args.group_column])

    x_dev, x_test, y_dev, y_test, _, group_test = train_test_split(
        features, y, groups, test_size=0.2, stratify=y, random_state=42
    )

    out_of_fold = np.zeros(len(y_dev))
    fold_metrics = []
    splitter = StratifiedKFold(n_splits=args.folds, shuffle=True, random_state=42)
    for train_index, valid_index in splitter.split(x_dev, y_dev):
        model = HistGradientBoostingClassifier(random_state=42)
        model.fit(x_dev.iloc[train_index], y_dev[train_index])
        scores = model.predict_proba(x_dev.iloc[valid_index])[:, 1]
        out_of_fold[valid_index] = scores
        fold_metrics.append((roc_auc_score(y_dev[valid_index], scores),
                             average_precision_score(y_dev[valid_index], scores)))

    # The threshold comes from development predictions so the test set stays untouched.
    threshold = best_f1_threshold(y_dev, out_of_fold)
    final = HistGradientBoostingClassifier(random_state=42).fit(x_dev, y_dev)
    test_scores = final.predict_proba(x_test)[:, 1]
    predicted = (test_scores >= threshold).astype(int)

    background = x_dev.sample(min(100, len(x_dev)), random_state=42)
    explained = x_test.head(args.shap_rows)
    explanation = shap.Explainer(final, background)(explained)
    importance = np.abs(explanation.values).mean(axis=0)

    roc_values, pr_values = zip(*fold_metrics)
    print(json.dumps({
        "cv_roc_auc_mean": float(np.mean(roc_values)),
        "cv_roc_auc_std": float(np.std(roc_values)),
        "cv_pr_auc_mean": float(np.mean(pr_values)),
        "cv_pr_auc_std": float(np.std(pr_values)),
        "test_roc_auc": float(roc_auc_score(y_test, test_scores)),
        "test_pr_auc": float(average_precision_score(y_test, test_scores)),
        "test_prevalence": float(y_test.mean()),
        "threshold": threshold,
        "bias": bias_report(y_test, predicted,
                            (group_test == args.disadvantaged).to_numpy()),
        "mean_abs_shap": dict(sorted(
            zip(features.columns, map(float, importance)), key=lambda kv: -kv[1]
        )),
    }, indent=2))


if __name__ == "__main__":
    main()
