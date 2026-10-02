"""Convert a CSV or JSON Lines file into Hive-partitioned, Snappy-compressed Parquet.

Reads the input in chunks so memory stays bounded. Output may be a local directory
or an s3:// URI (pyarrow resolves AWS credentials through the standard chain).
"""
import argparse
import uuid

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds
from pyarrow import fs


def read_chunks(path, chunk_size, string_columns):
    dtypes = {name: "string" for name in string_columns}
    if path.endswith((".jsonl", ".jsonl.gz")):
        return pd.read_json(path, lines=True, chunksize=chunk_size, dtype=dtypes or True)
    return pd.read_csv(path, chunksize=chunk_size, dtype=dtypes)


def add_date_partitions(frame, column):
    stamps = pd.to_datetime(frame[column], utc=True, errors="coerce")
    bad = int(stamps.isna().sum())
    if bad:
        raise ValueError(f"{bad} rows have a missing or unparseable value in {column}")
    frame[column] = stamps
    frame["year"] = stamps.dt.strftime("%Y")
    frame["month"] = stamps.dt.strftime("%m")
    return frame


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="local CSV or JSONL file")
    parser.add_argument("--output", required=True, help="local directory or s3://bucket/prefix")
    parser.add_argument("--timestamp-column", required=True)
    parser.add_argument("--partition-columns", nargs="*", default=[],
                        help="extra low-cardinality partition columns")
    parser.add_argument("--string-columns", nargs="*", default=[],
                        help="columns to force to string, for example IDs with leading zeros")
    parser.add_argument("--chunk-size", type=int, default=200_000)
    parser.add_argument("--max-partition-values", type=int, default=1000)
    args = parser.parse_args()

    if "://" in args.output:
        filesystem, root = fs.FileSystem.from_uri(args.output)
    else:
        filesystem, root = fs.LocalFileSystem(), args.output

    partitions = ["year", "month", *args.partition_columns]
    forced_strings = sorted(set(args.string_columns) | set(args.partition_columns))
    run_id = uuid.uuid4().hex
    schema = None
    seen = set()
    rows = 0

    for index, frame in enumerate(read_chunks(args.input, args.chunk_size, forced_strings)):
        frame = add_date_partitions(frame, args.timestamp_column)
        for name in args.partition_columns:
            frame[name] = frame[name].astype("string").fillna("unknown")
        seen.update(frame[partitions].itertuples(index=False, name=None))
        if len(seen) > args.max_partition_values:
            raise ValueError("too many partitions; choose lower-cardinality partition columns")

        # The first chunk fixes the schema so every file has identical column types.
        # A later incompatible value raises instead of silently drifting.
        table = pa.Table.from_pandas(frame, schema=schema, preserve_index=False)
        if schema is None:
            empty = [field.name for field in table.schema if pa.types.is_null(field.type)]
            if empty:
                raise ValueError(f"columns entirely null in first chunk; add to --string-columns: {empty}")
            schema = table.schema

        ds.write_dataset(
            table,
            base_dir=root,
            filesystem=filesystem,
            format="parquet",
            partitioning=ds.partitioning(
                pa.schema([table.schema.field(name) for name in partitions]), flavor="hive"
            ),
            basename_template=f"part-{run_id}-{index:05d}-{{i}}.parquet",
            file_options=ds.ParquetFileFormat().make_write_options(compression="snappy"),
            existing_data_behavior="overwrite_or_ignore",
        )
        rows += table.num_rows
        print(f"Chunk {index}: wrote {table.num_rows} rows")

    # Each run uses a new file name prefix, so rerunning appends duplicates.
    # Write to a fresh output prefix when you need idempotent results.
    print(f"Done: {rows} rows, {len(seen)} partitions, run id {run_id}")


if __name__ == "__main__":
    main()
