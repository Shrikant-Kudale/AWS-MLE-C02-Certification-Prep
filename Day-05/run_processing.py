"""Launch text_prep.py as a SageMaker Processing job (SageMaker Python SDK v2)."""
import argparse
import pathlib

import boto3
import sagemaker
from sagemaker.processing import ProcessingInput, ProcessingOutput
from sagemaker.sklearn.processing import SKLearnProcessor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role-arn", required=True)
    parser.add_argument("--input-s3", required=True)
    parser.add_argument("--output-s3", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--instance-type", default="ml.m5.large")
    parser.add_argument("--framework-version", default="1.2-1",
                        help="SageMaker scikit-learn container version")
    parser.add_argument("--kms-key-id", help="key for output encryption")
    args = parser.parse_args()

    session = sagemaker.Session(boto_session=boto3.Session(region_name=args.region))
    processor = SKLearnProcessor(
        framework_version=args.framework_version,
        role=args.role_arn,
        instance_type=args.instance_type,
        instance_count=1,
        base_job_name="mla-day05-text-prep",
        max_runtime_in_seconds=3600,
        output_kms_key=args.kms_key_id,
        sagemaker_session=session,
    )
    processor.run(
        code=str(pathlib.Path(__file__).with_name("text_prep.py")),
        inputs=[ProcessingInput(source=args.input_s3, destination="/opt/ml/processing/input")],
        outputs=[ProcessingOutput(output_name="prepared", source="/opt/ml/processing/output",
                                  destination=args.output_s3)],
        arguments=["--region", args.region],
        wait=True,
        logs=True,
    )
    print(f"Finished job {processor.latest_job.job_name}")


if __name__ == "__main__":
    main()
