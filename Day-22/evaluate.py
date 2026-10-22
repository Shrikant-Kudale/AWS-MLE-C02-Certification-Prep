"""Evaluation step: score the best model on the held-out test split and write evaluation.json."""
import json
import tarfile
from pathlib import Path

import pandas as pd
import xgboost as xgb
from sklearn.metrics import roc_auc_score

BASE = Path("/opt/ml/processing")


def main():
    work = Path("/tmp/model")  # container-local scratch space
    work.mkdir(parents=True, exist_ok=True)
    with tarfile.open(BASE / "model" / "model.tar.gz") as archive:
        member = archive.getmember("xgboost-model")
        archive.extract(member, path=work)

    booster = xgb.Booster()
    booster.load_model(str(work / "xgboost-model"))

    test = pd.read_csv(BASE / "test" / "test.csv", header=None)
    labels = test.iloc[:, 0]
    features = xgb.DMatrix(test.iloc[:, 1:].values)
    auc = float(roc_auc_score(labels, booster.predict(features)))

    report = {"binary_classification_metrics": {"auc": {"value": auc}}}
    output = BASE / "evaluation"
    output.mkdir(parents=True, exist_ok=True)
    (output / "evaluation.json").write_text(json.dumps(report), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
