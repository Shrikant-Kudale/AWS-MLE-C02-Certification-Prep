"""Processing step: deterministic split into headerless CSV with the label first."""
import argparse
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

BASE = Path("/opt/ml/processing")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label-column", required=True)
    args = parser.parse_args()

    files = sorted((BASE / "input").rglob("*.csv"))
    if not files:
        raise FileNotFoundError("No CSV files found in the input channel")
    data = pd.concat((pd.read_csv(path) for path in files), ignore_index=True)
    data = data.dropna(subset=[args.label_column]).drop_duplicates()
    ordered = [args.label_column] + [c for c in data.columns if c != args.label_column]
    data = data[ordered]

    train, holdout = train_test_split(
        data, test_size=0.3, random_state=42, stratify=data[args.label_column])
    validation, test = train_test_split(
        holdout, test_size=0.5, random_state=42, stratify=holdout[args.label_column])

    # XGBoost treats empty CSV fields as missing values, so no imputation is fitted here.
    for name, frame in (("train", train), ("validation", validation), ("test", test)):
        target = BASE / name
        target.mkdir(parents=True, exist_ok=True)
        frame.to_csv(target / f"{name}.csv", index=False, header=False)
        print(name, frame.shape)


if __name__ == "__main__":
    main()
