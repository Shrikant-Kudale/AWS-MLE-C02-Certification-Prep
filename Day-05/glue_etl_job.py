"""AWS Glue Spark job: deduplicate, type and engineer features, write partitioned Parquet."""
import sys

from awsglue.context import GlueContext
from awsglue.job import Job
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext
from pyspark.sql import Window
from pyspark.sql import functions as F

args = getResolvedOptions(
    sys.argv, ["JOB_NAME", "input_path", "output_path", "key_column", "timestamp_column"]
)

glue_context = GlueContext(SparkContext.getOrCreate())
spark = glue_context.spark_session
job = Job(glue_context)
job.init(args["JOB_NAME"], args)

key = args["key_column"]
stamp = args["timestamp_column"]

# transformation_ctx lets job bookmarks track which input files were processed.
source = glue_context.create_dynamic_frame.from_options(
    connection_type="s3",
    connection_options={"paths": [args["input_path"]], "recurse": True},
    format="csv",
    format_options={"withHeader": True},
    transformation_ctx="source",
)
frame = source.toDF()

if frame.columns:  # bookmarks can leave nothing new to process
    missing = [name for name in (key, stamp) if name not in frame.columns]
    if missing:
        raise ValueError(f"required columns missing: {missing}")

    frame = frame.withColumn(stamp, F.to_timestamp(F.col(stamp))).filter(
        F.col(key).isNotNull() & F.col(stamp).isNotNull()
    )

    # Keep the latest row per business key and timestamp within this run. All columns
    # break ties so reruns choose the same row.
    ties = [F.col(name).desc_nulls_last() for name in frame.columns if name not in (key, stamp)]
    window = Window.partitionBy(key, stamp).orderBy(*(ties or [F.col(key)]))
    frame = (
        frame.withColumn("_row", F.row_number().over(window))
        .filter(F.col("_row") == 1)
        .drop("_row")
    )

    # Stateless features only. Fitted statistics (means, vocabularies) belong in the
    # training pipeline, computed on the training split.
    if "amount" in frame.columns:
        frame = frame.withColumn("amount", F.col("amount").cast("double")).withColumn(
            "log_amount", F.when(F.col("amount") >= 0, F.log1p(F.col("amount")))
        )
    two_pi = 6.283185307179586
    frame = (
        frame.withColumn("hour_sin", F.sin(F.hour(stamp) * F.lit(two_pi / 24)))
        .withColumn("hour_cos", F.cos(F.hour(stamp) * F.lit(two_pi / 24)))
        .withColumn("year", F.date_format(stamp, "yyyy"))
        .withColumn("month", F.date_format(stamp, "MM"))
    )

    frame.write.mode("append").partitionBy("year", "month").option(
        "compression", "snappy"
    ).parquet(args["output_path"])
else:
    print("No new input data")

job.commit()
