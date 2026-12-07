"""Read-only resume API. DynamoDB is primary; packaged JSON is a logged fallback."""
import json
import logging
import os
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE_NAME = os.environ["RESUME_TABLE_NAME"]
PARTITION_KEY = "RESUME#PUBLIC"
DATA_PATH = Path(__file__).resolve().parents[1] / "resume.json"

with DATA_PATH.open(encoding="utf-8") as source_file:
    JSON_FALLBACK = json.load(source_file)

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)

ROUTES = {
    "/resume": ("", "resume"),
    "/personal": ("PERSONAL", "personal"),
    "/experience": ("EXPERIENCE#", "experience"),
    "/education": ("EDUCATION#", "education"),
    "/skills": ("SKILL#", "skills"),
}


def _from_items(items, route_name):
    if route_name == "resume":
        result = {"personal": {}, "experience": [], "education": [], "skills": []}
        for item in items:
            sort_key = item["SK"]
            value = item["data"]
            if sort_key == "PERSONAL":
                result["personal"] = value
            elif sort_key.startswith("EXPERIENCE#"):
                result["experience"].append(value)
            elif sort_key.startswith("EDUCATION#"):
                result["education"].append(value)
            elif sort_key.startswith("SKILL#"):
                result["skills"].append(value)
        return result
    if route_name == "personal":
        return items[0]["data"] if items else None
    if route_name == "skills":
        return [item["data"] for item in items]
    return [item["data"] for item in items]


def _query(prefix):
    key_condition = Key("PK").eq(PARTITION_KEY)
    if prefix:
        key_condition = key_condition & Key("SK").begins_with(prefix)
    response = table.query(KeyConditionExpression=key_condition, ConsistentRead=True)
    items = response.get("Items", [])
    while "LastEvaluatedKey" in response:
        response = table.query(
            KeyConditionExpression=key_condition,
            ConsistentRead=True,
            ExclusiveStartKey=response["LastEvaluatedKey"],
        )
        items.extend(response.get("Items", []))
    return items


def _response(status_code, payload, data_source="dynamodb"):
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Access-Control-Allow-Origin": "*",
            "X-Resume-Data-Source": data_source,
            "Cache-Control": "public, max-age=60",
        },
        "body": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
    }


def handler(event, context):
    method = event.get("httpMethod", "GET").upper()
    if method == "OPTIONS":
        return _response(204, {})
    if method != "GET":
        return _response(405, {"message": "Method not allowed"})

    path = event.get("resource") or event.get("path") or "/"
    route = ROUTES.get(path)
    if route is None:
        return _response(404, {"message": "Route not found"})

    prefix, route_name = route
    try:
        items = _query(prefix)
        if not items:
            # Allows an invocation to serve the bundled example if the seed has not run.
            # The header and warning log make the fallback visible to operators.
            logger.warning("No DynamoDB rows for %s; serving packaged JSON fallback", route_name)
            data = JSON_FALLBACK if route_name == "resume" else JSON_FALLBACK.get(route_name)
            if data is None:
                return _response(404, {"message": "Resume section not found"}, "json-fallback")
            return _response(200, data, "json-fallback")
        return _response(200, _from_items(items, route_name))
    except Exception:
        logger.exception("Resume query failed for route %s", route_name)
        return _response(500, {"message": "Unable to load resume data"})
