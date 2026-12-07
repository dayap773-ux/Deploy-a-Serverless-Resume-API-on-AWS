# Serverless Resume API

An AWS SAM / CloudFormation project for a read-only resume API. API Gateway REST routes require an API key and use a per-API usage plan. A Python Lambda reads the bundled `resume.json` as a startup fallback and queries DynamoDB as its primary data source. A separate custom-resource Lambda seeds the same JSON document into DynamoDB during stack creation or when the data version changes.

## Package contents

- `template.yaml` - SAM template for API Gateway, Lambda, DynamoDB, API key/usage plan, logs, and the JSON seed custom resource.
- `resume.json` - Clearly fictional sample resume data. Replace it with your own data before deployment.
- `src/api/app.py` - GET endpoint handler.
- `src/seed/app.py` - CloudFormation custom-resource handler that synchronizes the JSON document to DynamoDB.

## API routes

All routes use `GET` and require the `x-api-key` header.

| Route | Returns |
|---|---|
| `/resume` | Complete resume document |
| `/personal` | Contact and summary fields |
| `/experience` | Work history |
| `/education` | Education entries |
| `/skills` | Skills list |

The DynamoDB table uses partition key `PK` and sort key `SK`. Each resume row uses `PK=RESUME#PUBLIC`; sort keys are `PERSONAL`, `EXPERIENCE#0001`, `EDUCATION#0001`, and `SKILL#0001` (with zero-padded sequence values). The table is on-demand, encrypted at rest, and retained when the stack is deleted.

## Replace the sample resume

Edit `resume.json` and keep the top-level keys `personal`, `experience`, `education`, and `skills`. Do not put credentials, private addresses, birth dates, or other sensitive information in a public resume API. Increment the `ResumeDataVersion` parameter in `template.yaml` whenever you change the JSON so CloudFormation invokes the seed resource again. The seed function treats the JSON as the source of truth for the `RESUME#PUBLIC` partition and replaces those rows on update.

## Deploy

Prerequisites: an AWS sandbox account, AWS CLI credentials for that account, and AWS SAM CLI.

From this directory:

```bash
sam validate --lint --template-file template.yaml
sam build --template-file template.yaml
sam deploy --guided --template-file .aws-sam/build/template.yaml
```

Review the change set and IAM permissions before approving deployment. The stack creates billable AWS resources. AWS CLI and SAM CLI were not available on PATH in this workspace, so validation and deployment were not run.

## Get the API key and call the API

SAM creates a generated API key and associates it with the usage plan. After deployment, open **API Gateway → API keys**, select the key associated with this API's usage plan, and reveal/copy its value. Do not commit or publish the key. Pass it in the `x-api-key` header:

```bash
curl -H "x-api-key: $API_KEY" "https://API_ID.execute-api.REGION.amazonaws.com/prod/resume"
curl -H "x-api-key: $API_KEY" "https://API_ID.execute-api.REGION.amazonaws.com/prod/experience"
```

The example plan targets 5 requests/second, burst 10, and 10,000 requests/month. API Gateway usage-plan throttles and quotas are best-effort targets, not hard security or spend limits. **API keys are for metering/throttling, not user authentication or authorization.** For private or user-specific resume data, add Cognito, IAM authorization, or a Lambda authorizer and restrict data access accordingly. See AWS guidance on [usage plans and API keys](https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-api-usage-plans.html).

## Data lifecycle and teardown

The DynamoDB table uses `DeletionPolicy: Retain` to avoid deleting resume data with the stack. Export the table if needed, then explicitly delete it from DynamoDB when you intend to remove the data. Remove the stack after checking the CloudFormation change set; generated API Gateway, Lambda, logs, and usage-plan resources are removed by stack deletion. Review retained data and CloudWatch log retention against your privacy requirements.
