import os

import aws_cdk as cdk

from stacks.url_shortener_stack import UrlShortenerStack

app = cdk.App()

UrlShortenerStack(
    app,
    "UrlShortener",
    env=cdk.Environment(
        account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
        region=os.environ.get("CDK_DEFAULT_REGION"),
    ),
)
app.synth()