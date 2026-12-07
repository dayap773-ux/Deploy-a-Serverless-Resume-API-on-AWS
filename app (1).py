"""CloudFormation custom resource to synchronize bundled resume JSON to DynamoDB."""
import json
import logging
import time
import urllib.request
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

DATA_PATH = Path(__file__).resolve().parents[1] / "resume.json"
dynamodb = boto3.resource("dynamodb")


def _send_response(event, context, status, data=None, reason=None):
    response = {
        "Status": status,
        "Reason": reason or f"See CloudWatch log stream: {context.log_stream_name}",
        "PhysicalResourceId": event.get("PhysicalResourceId") or f"resume-seed-{event['StackId'].split('/')[-1]}",
        "StackId": event["StackId"],
        "RequestId": event["RequestId"],
        "LogicalResourceId": event["LogicalResourceId"],
        "NoEcho": True,
        "Data": data or {},
    }
    body = json.dumps(response).encode("utf-8")
    request = urllib.request.Request(
        event["ResponseURL"],
        data=body,
        headers={"content-type": "", "content-length": str(len(body))},
        method="PUT",
    )
    with urllib.request.urlopen(request, timeout=10) as response_stream:
        logger.info("CloudFormation custom resource response HTTP %s", response_stream.status)


def _rows(document):
    rows = [{"PK": "RESUME#PUBLIC", "SK": "PERSONAL", "data": document["personal"]}]
    for category in ("experience", "education", "skills"):
        values = document[category]
        prefix = {"experience": "EXPERIENCE", "education": "EDUCATION", "skills": "SKILL"}[category]
        for index, value in enumerate(values, start=1):
            rows.append({"PK": "RESUME#PUBLIC", "SK": f"{prefix}#{index:04d}", "data": value})
    return rows


def _replace_partition(table, rows):
    response = table.query(
        KeyConditionExpression=Key("PK").eq("RESUME#PUBLIC"),
        ProjectionExpression="PK, SK",
        ConsistentRead=True,
    )
    old_keys = response.get("Items", [])
    while "LastEvaluatedKey" in response:
        response = table.query(
            KeyConditionExpression=Key("PK").eq("RESUME#PUBLIC"),
            ProjectionExpression="PK, SK",
            ConsistentRead=True,
            ExclusiveStartKey=response["LastEvaluatedKey"],
        )
        old_keys.extend(response.get("Items", []))

    with table.batch_writer(overwrite_by_pkeys=["PK", "SK"]) as batch:
        for key in old_keys:
            batch.delete_item(Key={"PK": key["PK"], "SK": key["SK"]})
        for row in rows:
            batch.put_item(Item=row)


def handler(event, context):
    request_type = event.get("RequestType")
    if request_type == "Delete":
        _send_response(event, context, "SUCCESS", {"Message": "Resume rows retained with the table."})
        return

    try:
        table_name = event["ResourceProperties"]["TableName"]
        with DATA_PATH.open(encoding="utf-8") as source_file:
            document = json.load(source_file)
        rows = _rows(document)
        table = dynamodb.Table(table_name)
        _replace_partition(table, rows)
        _send_response(event, context, "SUCCESS", {"RowCount": len(rows)})
    except Exception as exc:
        logger.exception("Resume data synchronization failed")
        _send_response(event, context, "FAILED", reason=str(exc)[:800])
