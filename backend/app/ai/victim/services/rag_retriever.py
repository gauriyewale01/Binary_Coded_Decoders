"""Grounded retrieval over the curated AEGIS safety knowledge base."""
import json
import os
from typing import Dict, Any, List


class KnowledgeRetriever:
    def __init__(self, kb_dir: str | None = None):
        if kb_dir is None:
            here = os.path.dirname(os.path.abspath(__file__))
            kb_dir = os.path.normpath(os.path.join(here, "..", "knowledge_base"))
        self.kb_dir = kb_dir
        self.documents: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if not os.path.isdir(self.kb_dir):
            return
        for fn in sorted(os.listdir(self.kb_dir)):
            if fn.endswith(".json"):
                with open(os.path.join(self.kb_dir, fn), "r", encoding="utf-8") as f:
                    self.documents.append(json.load(f))

    def retrieve(self, query_or_category: str, language: str = "en") -> Dict[str, Any]:
        q = (query_or_category or "").lower()
        lang = language if language in ("en", "hi", "mr") else "en"

        if any(k in q for k in ("flood", "water", "inundat", "बाढ़", "पानी", "पूर")):
            cat = "flood"
        elif any(k in q for k in ("landslide", "mud", "slope", "भूस्खलन", "दरड")):
            cat = "landslide"
        elif any(k in q for k in ("family", "father", "mother", "missing", "relief centre", "परिवार", "कुटुंब", "location")):
            cat = "family_assistance"
        elif any(k in q for k in ("evacuat", "battery", "charge", "carry", "sms", "बैटरी", "स्थलांतर", "निकासी")):
            cat = "evacuation"
        else:
            cat = "evacuation"

        for doc in self.documents:
            if doc.get("category") == cat:
                localized = doc["guidance"].get(lang) or doc["guidance"]["en"]
                return {
                    "kb_id": doc["id"],
                    "category": cat,
                    "source": doc["source"],
                    "title": localized["title"],
                    "immediate_actions": localized["immediate_actions"],
                    "precautions": localized["precautions"],
                }
        return {
            "kb_id": "KB-FALLBACK",
            "category": "general",
            "source": "Safe Fallback",
            "title": "Emergency Safety Guidance",
            "immediate_actions": ["Move to a safe location if you are in danger and contact official emergency services."],
            "precautions": ["Only rely on verified official updates."],
        }
