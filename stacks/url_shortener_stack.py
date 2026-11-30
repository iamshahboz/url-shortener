from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
    aws_apigateway as apigw,
    aws_dynamodb as dynamodb,
    aws_iam as iam,
    aws_lambda as _lambda,
    aws_logs as logs,
)
from constructs import Construct

ROOT = Path(__file__).resolve().parent.parent


class UrlShortenerStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ---- Storage: one item per short link, partition key = short code ----
        table = dynamodb.Table(
            self,
            "LinksTable",
            partition_key=dynamodb.Attribute(name="code", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,  # no capacity planning, ~free at demo scale
            time_to_live_attribute="expires_at",  # DynamoDB deletes expired links automatically
            removal_policy=RemovalPolicy.DESTROY,  # demo setting: table is deleted with the stack
        )

        # ---- Compute: one Lambda handling all routes ----
        fn = _lambda.Function(
            self,
            "ShortenerFunction",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=_lambda.Code.from_asset(str(ROOT / "functions" / "shortener")),
            memory_size=256,
            timeout=Duration.seconds(10),
            environment={"TABLE_NAME": table.table_name, "LOG_LEVEL": "INFO"},
            log_group=logs.LogGroup(
                self,
                "ShortenerLogs",
                retention=logs.RetentionDays.TWO_WEEKS,
                removal_policy=RemovalPolicy.DESTROY,
            ),
        )

        # Least privilege: only the three operations the code actually uses
        fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:UpdateItem"],
                resources=[table.table_arn],
            )
        )

        # ---- API: REST API with proxy integration and throttling (abuse/cost protection) ----
        api = apigw.LambdaRestApi(
            self,
            "ShortenerApi",
            handler=fn,
            proxy=True,
            cloud_watch_role=False,  # avoid changing an account-wide API Gateway setting
            deploy_options=apigw.StageOptions(
                stage_name="prod",
                throttling_rate_limit=10,  # requests per second
                throttling_burst_limit=20,
            ),
        )

        CfnOutput(self, "ApiUrl", value=api.url)
        CfnOutput(self, "TableName", value=table.table_name)
        CfnOutput(self, "FunctionName", value=fn.function_name)