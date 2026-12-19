"""Storage abstraction: Local JSON/in-memory mode or AWS DynamoDB."""
import os
import json
from typing import Dict, Any, List, Optional


class BaseStore:
    def save_suggestion(self, item: Dict[str, Any]) -> bool: ...
    def has_event(self, victim_id: str, event_id: str) -> bool: ...
    def list_suggestions(self, victim_id: str) -> List[Dict[str, Any]]: ...
    def mark_read(self, victim_id: str, suggestion_id: str) -> Optional[Dict[str, Any]]: ...
    def append_chat(self, victim_id: str, message: Dict[str, Any]) -> None: ...
    def get_chat_history(self, victim_id: str) -> List[Dict[str, Any]]: ...


class LocalMemoryStore(BaseStore):
    """Safe local development store (never pretends AWS DynamoDB is live)."""

    def __init__(self, persist_path: str | None = None):
        self.persist_path = persist_path
        self.suggestions: List[Dict[str, Any]] = []
        self.seen_events: set[str] = set()
        self.chats: Dict[str, List[Dict[str, Any]]] = {}
        if persist_path and os.path.isfile(persist_path):
            with open(persist_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.suggestions = data.get("suggestions", [])
                self.seen_events = set(data.get("seen_events", []))
                self.chats = data.get("chats", {})

    def _flush(self) -> None:
        if not self.persist_path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.persist_path)), exist_ok=True)
        with open(self.persist_path, "w", encoding="utf-8") as f:
            json.dump({
                "suggestions": self.suggestions,
                "seen_events": sorted(self.seen_events),
                "chats": self.chats,
            }, f, indent=2, ensure_ascii=False)

    def has_event(self, victim_id: str, event_id: str) -> bool:
        return f"{victim_id}:{event_id}" in self.seen_events

    def save_suggestion(self, item: Dict[str, Any]) -> bool:
        key = f"{item['victim_id']}:{item['trigger_event_id']}"
        if key in self.seen_events:
            return False  # deduplicate
        self.seen_events.add(key)
        self.suggestions.insert(0, item)
        self._flush()
        return True

    def list_suggestions(self, victim_id: str) -> List[Dict[str, Any]]:
        return [s for s in self.suggestions if s.get("victim_id") == victim_id]

    def mark_read(self, victim_id: str, suggestion_id: str) -> Optional[Dict[str, Any]]:
        for s in self.suggestions:
            if s.get("victim_id") == victim_id and s.get("suggestion_id") == suggestion_id:
                s["read_status"] = True
                self._flush()
                return s
        return None

    def append_chat(self, victim_id: str, message: Dict[str, Any]) -> None:
        self.chats.setdefault(victim_id, []).append(message)
        self._flush()

    def get_chat_history(self, victim_id: str) -> List[Dict[str, Any]]:
        return list(self.chats.get(victim_id, []))


class DynamoDBStore(BaseStore):
    """AWS DynamoDB adapter used when AEGIS_STORAGE_MODE=aws."""

    def __init__(self, suggestions_table: str, chat_table: str):
        import boto3
        from boto3.dynamodb.conditions import Key
        self._Key = Key
        ddb = boto3.resource("dynamodb")
        self.suggestions_tbl = ddb.Table(suggestions_table)
        self.chat_tbl = ddb.Table(chat_table)

    def has_event(self, victim_id: str, event_id: str) -> bool:
        items = self.list_suggestions(victim_id)
        return any(i.get("trigger_event_id") == event_id for i in items)

    def save_suggestion(self, item: Dict[str, Any]) -> bool:
        if self.has_event(item["victim_id"], item["trigger_event_id"]):
            return False
        self.suggestions_tbl.put_item(Item=item)
        return True

    def list_suggestions(self, victim_id: str) -> List[Dict[str, Any]]:
        res = self.suggestions_tbl.query(
            KeyConditionExpression=self._Key("victim_id").eq(victim_id)
        )
        return sorted(res.get("Items", []), key=lambda x: x.get("created_at", ""), reverse=True)

    def mark_read(self, victim_id: str, suggestion_id: str) -> Optional[Dict[str, Any]]:
        res = self.suggestions_tbl.update_item(
            Key={"victim_id": victim_id, "suggestion_id": suggestion_id},
            UpdateExpression="SET read_status = :r",
            ExpressionAttributeValues={":r": True},
            ReturnValues="ALL_NEW",
        )
        return res.get("Attributes")

    def append_chat(self, victim_id: str, message: Dict[str, Any]) -> None:
        self.chat_tbl.put_item(Item={"victim_id": victim_id, **message})

    def get_chat_history(self, victim_id: str) -> List[Dict[str, Any]]:
        res = self.chat_tbl.query(
            KeyConditionExpression=self._Key("victim_id").eq(victim_id)
        )
        return res.get("Items", [])


def get_store() -> BaseStore:
    mode = os.getenv("AEGIS_STORAGE_MODE", "local").strip().lower()
    if mode == "aws":
        return DynamoDBStore(
            suggestions_table=os.environ["SUGGESTIONS_TABLE"],
            chat_table=os.environ["CHAT_TABLE"],
        )
    persist = os.getenv("AEGIS_LOCAL_STORE_PATH")
    return LocalMemoryStore(persist_path=persist)
