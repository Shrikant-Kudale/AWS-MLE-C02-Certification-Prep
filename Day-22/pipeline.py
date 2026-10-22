"""SageMaker Pipeline: process, tune, evaluate, gate on AUC, register for approval.

Requires sagemaker>=2,<3. Executions launch billable processing and training jobs.
Input CSV: header row, binary label column given by --label-column, numeric features.
"""
import argparse
from pathlib import Path

import boto3
import sagemaker
from sagemaker.estimator import Estimator
from sagemaker.inputs import TrainingInput
from sagemaker.model import Model
from sagemaker.model_metrics import MetricsSource, ModelMetrics
from sagemaker.processing import ProcessingInput, ProcessingOutput, ScriptProcessor
from sagemaker.tuner import ContinuousParameter, HyperparameterTuner, IntegerParameter
from sagemaker.workflow.condition_step import ConditionStep
from sagemaker.workflow.conditions import ConditionGreaterThanOrEqualTo
from sagemaker.workflow.fail_step import FailStep
from sagemaker.workflow.functions import Join, JsonGet
from sagemaker.workflow.model_step import ModelStep
from sagemaker.workflow.parameters import ParameterFloat, ParameterString
from sagemaker.workflow.pipeline import Pipeline
from sagemaker.workflow.pipeline_context import PipelineSession
from sagemaker.workflow.properties import PropertyFile
from sagemaker.workflow.steps import CacheConfig, ProcessingStep, TuningStep

HERE = Path(__file__).resolve().parent


def build_pipeline(args):
    boto_session = boto3.Session(region_name=args.region)
    session = PipelineSession(boto_session=boto_session, default_bucket=args.bucket)
    base = f"s3://{args.bucket}/{args.pipeline_name}"
    image = sagemaker.image_uris.retrieve("xgboost", args.region, version="1.7-1")
    cache = CacheConfig(enable_caching=True, expire_after="P7D")

    input_data = ParameterString(name="InputDataUri", default_value=args.input_s3)
    threshold = ParameterFloat(name="AucThreshold", default_value=args.auc_threshold)

    processor = ScriptProcessor(
        image_uri=image, command=["python3"], role=args.role_arn,
        instance_type=args.processing_instance, instance_count=1, sagemaker_session=session)

    prepare = ProcessingStep(
        name="PrepareData",
        step_args=processor.run(
            code=str(HERE / "preprocess.py"),
            inputs=[ProcessingInput(source=input_data, destination="/opt/ml/processing/input")],
            outputs=[
                ProcessingOutput(output_name=name, source=f"/opt/ml/processing/{name}")
                for name in ("train", "validation", "test")
            ],
            arguments=["--label-column", args.label_column],
        ),
        cache_config=cache,
    )

    def output_uri(name):
        return prepare.properties.ProcessingOutputConfig.Outputs[name].S3Output.S3Uri

    estimator = Estimator(
        image_uri=image, role=args.role_arn, instance_type=args.training_instance,
        instance_count=1, output_path=f"{base}/models", sagemaker_session=session)
    estimator.set_hyperparameters(
        objective="binary:logistic", eval_metric="auc", num_round=150)
    tuner = HyperparameterTuner(
        estimator=estimator,
        objective_metric_name="validation:auc",
        objective_type="Maximize",
        hyperparameter_ranges={
            "eta": ContinuousParameter(0.01, 0.3, scaling_type="Logarithmic"),
            "max_depth": IntegerParameter(3, 8),
        },
        max_jobs=args.max_jobs,
        max_parallel_jobs=2,
        strategy="Bayesian",
    )
    tune = TuningStep(
        name="TuneModel",
        step_args=tuner.fit(inputs={
            "train": TrainingInput(output_uri("train"), content_type="text/csv"),
            "validation": TrainingInput(output_uri("validation"), content_type="text/csv"),
        }),
        cache_config=cache,
    )
    best_model = tune.get_top_model_s3_uri(
        top_k=0, s3_bucket=args.bucket, prefix=f"{args.pipeline_name}/models")

    report = PropertyFile(name="EvaluationReport", output_name="evaluation", path="evaluation.json")
    evaluate = ProcessingStep(
        name="EvaluateModel",
        step_args=processor.run(
            code=str(HERE / "evaluate.py"),
            inputs=[
                ProcessingInput(source=best_model, destination="/opt/ml/processing/model"),
                ProcessingInput(source=output_uri("test"), destination="/opt/ml/processing/test"),
            ],
            outputs=[ProcessingOutput(output_name="evaluation",
                                      source="/opt/ml/processing/evaluation")],
        ),
        property_files=[report],
        cache_config=cache,
    )

    metrics = ModelMetrics(model_statistics=MetricsSource(
        s3_uri=Join(on="/", values=[
            evaluate.properties.ProcessingOutputConfig.Outputs["evaluation"].S3Output.S3Uri,
            "evaluation.json",
        ]),
        content_type="application/json",
    ))
    model = Model(image_uri=image, model_data=best_model, role=args.role_arn,
                  sagemaker_session=session)
    register = ModelStep(
        name="RegisterModel",
        step_args=model.register(
            content_types=["text/csv"], response_types=["text/csv"],
            inference_instances=["ml.m5.large"], transform_instances=["ml.m5.xlarge"],
            model_package_group_name=args.model_package_group,
            approval_status="PendingManualApproval",
            model_metrics=metrics,
        ),
    )

    gate = ConditionStep(
        name="CheckAuc",
        conditions=[ConditionGreaterThanOrEqualTo(
            left=JsonGet(step_name=evaluate.name, property_file=report,
                         json_path="binary_classification_metrics.auc.value"),
            right=threshold,
        )],
        if_steps=[register],
        else_steps=[FailStep(name="AucTooLow",
                             error_message="Model AUC is below the required threshold.")],
    )

    return Pipeline(
        name=args.pipeline_name,
        parameters=[input_data, threshold],
        steps=[prepare, tune, evaluate, gate],
        sagemaker_session=session,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["upsert", "start", "status", "delete"])
    parser.add_argument("--region", required=True)
    parser.add_argument("--pipeline-name", default="day22-pipeline")
    parser.add_argument("--role-arn")
    parser.add_argument("--bucket")
    parser.add_argument("--input-s3")
    parser.add_argument("--label-column", default="label")
    parser.add_argument("--model-package-group", default="day22-models")
    parser.add_argument("--auc-threshold", type=float, default=0.75)
    parser.add_argument("--processing-instance", default="ml.m5.xlarge")
    parser.add_argument("--training-instance", default="ml.m5.xlarge")
    parser.add_argument("--max-jobs", type=int, default=4)
    parser.add_argument("--execution-arn")
    args = parser.parse_args()
    sm = boto3.client("sagemaker", region_name=args.region)

    if args.action == "upsert":
        if not (args.role_arn and args.bucket and args.input_s3):
            parser.error("upsert needs --role-arn, --bucket and --input-s3")
        response = build_pipeline(args).upsert(role_arn=args.role_arn)
        print(response["PipelineArn"])
    elif args.action == "start":
        parameters = [{"Name": "AucThreshold", "Value": str(args.auc_threshold)}]
        if args.input_s3:
            parameters.append({"Name": "InputDataUri", "Value": args.input_s3})
        response = sm.start_pipeline_execution(
            PipelineName=args.pipeline_name,
            PipelineParameters=parameters,
            ParallelismConfiguration={"MaxParallelExecutionSteps": 2},
        )
        print(response["PipelineExecutionArn"])
    elif args.action == "status":
        if not args.execution_arn:
            parser.error("status needs --execution-arn")
        steps = sm.list_pipeline_execution_steps(
            PipelineExecutionArn=args.execution_arn, SortOrder="Ascending")
        for step in steps["PipelineExecutionSteps"]:
            print(step["StepName"], step["StepStatus"], step.get("FailureReason", ""),
                  "(cache hit)" if "CacheHitResult" in step else "")
    else:
        sm.delete_pipeline(PipelineName=args.pipeline_name)
        print("Pipeline definition deleted. Model packages and S3 outputs remain.")


if __name__ == "__main__":
    main()
