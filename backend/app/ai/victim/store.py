"""PostgreSQL persistence for the Victim Proactive AI Assistant.

Implements the same store contract as the original module's LocalMemoryStore /
DynamoDBStore, backed by the AEGIS PostgreSQL database so suggestions and chat
history survive restarts and are shared across workers.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from ...db import get_connection
from .services.storage import BaseStore


class PostgresStore(BaseStore):
    def __init__(self, connection_factory=None):
        self._connect = connection_factory or get_connection

    def has_event(self, victim_id: str, event_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 AS found FROM victim_ai_suggestions WHERE victim_id=%s AND trigger_event_id=%s LIMIT 1",
                (victim_id, event_id),
            ).fetchone()
        return bool(row)

    def save_suggestion(self, item: Dict[str, Any]) -> bool:
        payload = {k: v for k, v in item.items() if k != "read_status"}
        with self._connect() as conn:
            row = conn.execute(
                """INSERT INTO victim_ai_suggestions
                   (suggestion_id, victim_id, trigger_event_id, event_type, category, priority, payload, read_status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s)
                   ON CONFLICT (victim_id, trigger_event_id) DO NOTHING
                   RETURNING suggestion_id""",
                (
                    item["suggestion_id"], item["victim_id"], item["trigger_event_id"],
                    item.get("event_type"), item.get("category"), item.get("priority"),
                    json.dumps(payload, ensure_ascii=False, default=str), bool(item.get("read_status", False)),
                ),
            ).fetchone()
        return bool(row)

    def list_suggestions(self, victim_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT payload, read_status FROM victim_ai_suggestions
                   WHERE victim_id=%s ORDER BY created_at DESC, suggestion_id DESC LIMIT 200""",
                (victim_id,),
            ).fetchall()
        items = []
        for row in rows:
            payload = row.get("payload") or {}
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except ValueError:
                    payload = {}
            payload = dict(payload)
            payload["read_status"] = bool(row.get("read_status"))
            items.append(payload)
        return items

    def mark_read(self, victim_id: str, suggestion_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """UPDATE victim_ai_suggestions SET read_status=TRUE
                   WHERE victim_id=%s AND suggestion_id=%s
                   RETURNING payload, read_status""",
                (victim_id, suggestion_id),
            ).fetchone()
        if not row:
            return None
        payload = row.get("payload") or {}
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                payload = {}
        payload = dict(payload)
        payload["read_status"] = True
        return payload

    def append_chat(self, victim_id: str, message: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO victim_ai_chat (victim_id, role, message, language) VALUES (%s,%s,%s,%s)",
                (victim_id, message.get("role") or "user", message.get("message") or "", message.get("language") or "en"),
            )

    def get_chat_history(self, victim_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT role, message, language, created_at FROM victim_ai_chat
                   WHERE victim_id=%s ORDER BY chat_id ASC LIMIT 500""",
                (victim_id,),
            ).fetchall()
        return [
            {
                "role": row.get("role"),
                "message": row.get("message"),
                "language": row.get("language"),
                "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
            }
            for row in rows
        ]
