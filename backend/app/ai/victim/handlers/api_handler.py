"""API Gateway Lambda handler for chat, suggestions, and mark-read endpoints."""
import json
from typing import Dict, Any

from app.ai.victim.services.assistant_engine import VictimAssistantEngine
from app.ai.victim.services.storage import get_store


def _resp(status: int, body: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def lambda_handler(event: Dict[str, Any], context: Any = None, engine=None, store=None) -> Dict[str, Any]:
    engine = engine or VictimAssistantEngine()
    store = store or get_store()

    method = (event.get("httpMethod") or "GET").upper()
    path = event.get("path") or ""
    body = json.loads(event["body"]) if event.get("body") else {}
    params = event.get("queryStringParameters") or {}

    # Authorization: in production verify Cognito JWT sub matches victim_id
    auth_claims = (event.get("requestContext") or {}).get("authorizer", {}).get("claims", {})
    victim_id = auth_claims.get("sub") or body.get("victim_id") or params.get("victim_id")
    if not victim_id:
        return _resp(401, {"error": "Missing authenticated victim_id"})

    if method == "GET" and path.endswith("/suggestions"):
        return _resp(200, {"suggestions": store.list_suggestions(victim_id)})

    if method == "POST" and path.endswith("/suggestions/read"):
        sid = body.get("suggestion_id")
        if not sid:
            return _resp(400, {"error": "suggestion_id is required"})
        updated = store.mark_read(victim_id, sid)
        if not updated:
            return _resp(404, {"error": "Suggestion not found"})
        return _resp(200, {"suggestion": updated})

    if method == "POST" and path.endswith("/chat"):
        question = (body.get("message") or "").strip()
        if not question:
            return _resp(400, {"error": "message is required"})
        lang = body.get("language", "en")
        store.append_chat(victim_id, {"role": "user", "message": question, "language": lang})
        reply = engine.answer_question(victim_id, question, language=lang)
        store.append_chat(victim_id, {"role": "assistant", "message": reply["answer"], "language": lang})
        return _resp(200, reply)

    if method == "GET" and path.endswith("/chat/history"):
        return _resp(200, {"history": store.get_chat_history(victim_id)})

    return _resp(404, {"error": f"Route not found: {method} {path}"})
