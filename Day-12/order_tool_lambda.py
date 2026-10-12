"""Order tool Lambda for Bedrock Agents Classic (OpenAPI action group) and AgentCore Gateway.

Sample data is held in memory for the lab. A production tool would read a database
and authorize the caller from trusted identity, never from model-supplied text.
"""
import hashlib
import json
import re

ORDERS = {
    "ORD-1001": {"status": "DELIVERED", "items": ["running shoes"]},
    "ORD-1002": {"status": "IN_TRANSIT", "items": ["rain jacket"]},
}
ORDER_ID = re.compile(r"^ORD-\d{4}$")


def get_order(arguments):
    order_id = str(arguments.get("orderId", ""))
    if not ORDER_ID.match(order_id):
        return 400, {"error": "orderId must look like ORD-1234"}
    if order_id not in ORDERS:
        return 404, {"error": "order not found"}
    return 200, {"orderId": order_id, **ORDERS[order_id]}


def create_return(arguments):
    status, order = get_order(arguments)
    if status != 200:
        return status, order
    reason = str(arguments.get("reason", "")).strip()
    if not reason or len(reason) > 500:
        return 400, {"error": "reason must contain 1 to 500 characters"}
    if order["status"] != "DELIVERED":
        return 409, {"error": "only delivered orders can be returned"}
    # Deterministic ID keeps retries of the same request idempotent.
    digest = hashlib.sha256(order["orderId"].encode()).hexdigest()[:10]
    return 201, {"returnId": f"RET-{digest}", "orderId": order["orderId"]}


OPERATIONS = {"getOrder": get_order, "createReturn": create_return}
ROUTES = {("/orders/{orderId}", "GET"): get_order, ("/returns", "POST"): create_return}


def handle_agent_event(event):
    arguments = {p["name"]: p["value"] for p in event.get("parameters", [])}
    body = event.get("requestBody", {}).get("content", {}).get("application/json", {})
    arguments.update({p["name"]: p["value"] for p in body.get("properties", [])})

    operation = ROUTES.get((event["apiPath"], event["httpMethod"].upper()))
    if operation is None:
        status, payload = 404, {"error": "unknown operation"}
    else:
        status, payload = operation(arguments)

    return {
        "messageVersion": "1.0",
        "response": {
            "actionGroup": event["actionGroup"],
            "apiPath": event["apiPath"],
            "httpMethod": event["httpMethod"],
            "httpStatusCode": status,
            "responseBody": {"application/json": {"body": json.dumps(payload)}},
        },
        "sessionAttributes": event.get("sessionAttributes", {}),
        "promptSessionAttributes": event.get("promptSessionAttributes", {}),
    }


def handle_gateway_event(event, context):
    # Gateway passes tool arguments as the event and the tool name in client context,
    # formatted as "<targetName>___<toolName>".
    custom = getattr(context.client_context, "custom", None) or {}
    tool_name = custom.get("bedrockAgentCoreToolName", "").split("___")[-1]
    operation = OPERATIONS.get(tool_name)
    if operation is None:
        return {"statusCode": 404, "error": f"unknown tool: {tool_name}"}
    status, payload = operation(event)
    return {"statusCode": status, **payload}


def handler(event, context):
    if "actionGroup" in event:
        return handle_agent_event(event)
    return handle_gateway_event(event, context)
