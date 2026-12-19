"""Core proactive + conversational Victim AI engine with safety guardrails."""
import os
import json
import uuid
from typing import Dict, Any, Optional

from app.ai.victim.models.schemas import AegisEvent, ProactiveSuggestion
from app.ai.victim.services.rag_retriever import KnowledgeRetriever


class VictimAssistantEngine:
    """
    Combines grounded safety knowledge retrieval with optional Amazon Bedrock
    generation. When Bedrock is not enabled/configured, clearly uses local
    deterministic templates flagged with is_mock_ai=True.
    """

    def __init__(self, retriever: Optional[KnowledgeRetriever] = None):
        self.retriever = retriever or KnowledgeRetriever()
        self.use_bedrock = os.getenv("AEGIS_USE_BEDROCK", "false").strip().lower() == "true"
        self.bedrock_model_id = os.getenv("BEDROCK_MODEL_ID", "anthropic.claude-3-haiku-20240307-v1:0")

    def _call_bedrock_if_enabled(self, prompt: str) -> Optional[str]:
        if not self.use_bedrock:
            return None
        import boto3
        client = boto3.client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "ap-south-1"))
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 350,
            "temperature": 0.2,
            "messages": [{"role": "user", "content": prompt}],
        }
        resp = client.invoke_model(modelId=self.bedrock_model_id, body=json.dumps(body))
        payload = json.loads(resp["body"].read())
        return payload["content"][0]["text"]

    def build_proactive_suggestion(self, event: AegisEvent) -> ProactiveSuggestion:
        event.validate()
        lang = event.language
        sug_id = f"SUG-{uuid.uuid4().hex[:8].upper()}"

        if event.event_type == "SOS_FAILED" or (event.event_type == "SOS_SUBMITTED" and not event.submission_confirmed):
            title_map = {
                "en": "SOS not yet confirmed — retry safely",
                "hi": "SOS की पुष्टि नहीं हुई — सुरक्षित रूप से पुनः प्रयास करें",
                "mr": "SOS ची पुष्टी झाली नाही — पुन्हा प्रयत्न करा",
            }
            msg_map = {
                "en": "Your SOS could NOT be confirmed as received by the server (it may be offline or pending). Do not assume rescue has been notified. Move to a safer spot if possible, try sending again when signal returns, or call local emergency services directly.",
                "hi": "आपके SOS के प्राप्त होने की पुष्टि सर्वर से नहीं हुई है (नेटवर्क या ऑफ़लाइन स्थिति हो सकती है)। यह न मानें कि सहायता टीम को सूचना मिल गई है। कृपया सुरक्षित स्थान पर जाएँ और सीधे आपातकालीन सेवा को कॉल करें।",
                "mr": "तुमचा SOS सर्व्हरवर पोहोचल्याची पुष्टी झालेली नाही. मदत पथकाला माहिती मिळाली असे गृहीत धरू नका. कृपया सुरक्षित ठिकाणी जा आणि थेट आपत्कालीन सेवेला कॉल करा.",
            }
            kb = self.retriever.retrieve(event.hazard_type or "evacuation", lang)
            return ProactiveSuggestion(
                suggestion_id=sug_id,
                victim_id=event.victim_id,
                trigger_event_id=event.event_id,
                event_type="SOS_FAILED",
                category="sos_status",
                priority="urgent",
                title=title_map[lang],
                message=msg_map[lang],
                recommended_actions=kb["immediate_actions"],
                precautions=kb["precautions"],
                verification_status="awaiting_confirmation",
                language=lang,
                source_type="ai_guidance",
                is_mock_ai=not self.use_bedrock,
            )

        if event.event_type == "SOS_SUBMITTED":
            hazard = event.hazard_type or "flood"
            kb = self.retriever.retrieve(hazard, lang)
            status = event.report_status or "Received"
            title_map = {
                "en": f"SOS received ({status}) — immediate safety steps",
                "hi": f"SOS प्राप्त हुआ ({status}) — तुरंत सुरक्षा कदम",
                "mr": f"SOS प्राप्त झाला ({status}) — त्वरित सुरक्षा उपाय",
            }
            msg_map = {
                "en": f"Your SOS report has been submitted with status '{status}'. This confirms submission only — rescue dispatch is not confirmed unless officially updated. While waiting, please follow the safety steps below.",
                "hi": f"आपकी SOS रिपोर्ट '{status}' स्थिति के साथ जमा हो गई है। यह केवल रिपोर्ट प्राप्त होने की पुष्टि है — आधिकारिक अपडेट आने तक बचाव दल के रवाना होने की पुष्टि नहीं है।",
                "mr": f"तुमचा SOS अहवाल '{status}' स्थितीसह जमा झाला आहे. ही फक्त नोंद झाल्याची पुष्टी आहे — अधिकृत अपडेट येईपर्यंत बचाव पथक निघाल्याची पुष्टी नाही.",
            }
            return ProactiveSuggestion(
                suggestion_id=sug_id,
                victim_id=event.victim_id,
                trigger_event_id=event.event_id,
                event_type=event.event_type,
                category="emergency_sos",
                priority="urgent",
                title=title_map[lang],
                message=msg_map[lang],
                recommended_actions=kb["immediate_actions"],
                precautions=kb["precautions"],
                verification_status="verified",
                language=lang,
                source_type="ai_guidance",
                is_mock_ai=not self.use_bedrock,
            )

        if event.event_type in ("FAMILY_MEMBER_UPDATE", "FAMILY_LOCATION_UPDATED"):
            kb = self.retriever.retrieve("family_assistance", lang)
            label = event.family_member_label or "your family member"
            vstat = event.verification_status
            centre = event.authorized_data.get("relief_centre_name")
            contact = event.authorized_data.get("authorized_contact")
            if vstat == "verified":
                detail = f" at {centre}" if centre else ""
                title_map = {
                    "en": "Verified family member update",
                    "hi": "परिवार के सदस्य का सत्यापित अपडेट",
                    "mr": "कुटुंबातील सदस्याचे सत्यापित अपडेट",
                }
                msg_map = {
                    "en": f"An authorized update reports {label}{detail}. Verification status: verified. Check the timestamp and follow safe access instructions before travelling."
                          + (f" Authorized contact: {contact}." if contact else ""),
                    "hi": f"{label}{detail} के बारे में एक सत्यापित अपडेट उपलब्ध है। कृपया समय जाँचें और यात्रा से पहले आधिकारिक सुरक्षा जानकारी देखें।"
                          + (f" अधिकृत संपर्क: {contact}." if contact else ""),
                    "mr": f"{label}{detail} बद्दल एक सत्यापित अपडेट उपलब्ध आहे. कृपया वेळ तपासा आणि प्रवासापूर्वी अधिकृत सुरक्षा सूचना पहा."
                          + (f" अधिकृत संपर्क: {contact}." if contact else ""),
                }
                source_type = "verified_update"
                prio = "high"
            else:
                title_map = {
                    "en": "Unverified family report — confirm before travelling",
                    "hi": "असत्यापित पारिवारिक सूचना — यात्रा से पहले पुष्टि करें",
                    "mr": "असत्यापित कौटुंबिक माहिती — प्रवासापूर्वी खात्री करा",
                }
                msg_map = {
                    "en": f"An update regarding {label} was received, but its verification status is '{vstat}'. It has NOT been confirmed by authorized personnel. Please do not travel to an unverified location alone.",
                    "hi": f"{label} से जुड़ी सूचना मिली है, लेकिन यह अभी '{vstat}' (पुष्टि नहीं) है। कृपया अधिकृत पुष्टि होने तक उस स्थान पर न जाएँ।",
                    "mr": f"{label} बद्दल माहिती मिळाली आहे, पण ती अद्याप '{vstat}' (पुष्टी नाही) आहे. कृपया अधिकृत खात्री होईपर्यंत त्या ठिकाणी जाऊ नका.",
                }
                source_type = "unverified_report"
                prio = "high"
            return ProactiveSuggestion(
                suggestion_id=sug_id,
                victim_id=event.victim_id,
                trigger_event_id=event.event_id,
                event_type=event.event_type,
                category="family_assistance",
                priority=prio,
                title=title_map[lang],
                message=msg_map[lang],
                recommended_actions=kb["immediate_actions"],
                precautions=kb["precautions"],
                verification_status=vstat,
                language=lang,
                source_type=source_type,
                is_mock_ai=not self.use_bedrock,
            )

        if event.event_type == "OFFICIAL_ALERT_ISSUED":
            kb = self.retriever.retrieve("evacuation", lang)
            alert_text = event.authorized_data.get("alert_text", "Official emergency advisory issued for your area.")
            title_map = {
                "en": "Official emergency alert",
                "hi": "आधिकारिक आपातकालीन अलर्ट",
                "mr": "अधिकृत आपत्कालीन इशारा",
            }
            return ProactiveSuggestion(
                suggestion_id=sug_id,
                victim_id=event.victim_id,
                trigger_event_id=event.event_id,
                event_type=event.event_type,
                category="official_alert",
                priority="urgent",
                title=title_map[lang],
                message=alert_text,
                recommended_actions=kb["immediate_actions"],
                precautions=kb["precautions"],
                verification_status="verified",
                language=lang,
                source_type="official_instruction",
                is_mock_ai=not self.use_bedrock,
            )

        # REPORT_SUBMITTED / REPORT_STATUS_CHANGED
        kb = self.retriever.retrieve(event.hazard_type or "evacuation", lang)
        st = event.report_status or "Under Review"
        return ProactiveSuggestion(
            suggestion_id=sug_id,
            victim_id=event.victim_id,
            trigger_event_id=event.event_id,
            event_type=event.event_type,
            category="report_status",
            priority="normal",
            title=f"Report status updated: {st}",
            message=f"Your report status is now '{st}'. Administration reviews incidents before assigning operational departments. No dispatch time is guaranteed by this message.",
            recommended_actions=kb["immediate_actions"][:2],
            precautions=kb["precautions"][:2],
            verification_status="verified",
            language=lang,
            source_type="ai_guidance",
            is_mock_ai=not self.use_bedrock,
        )

    def answer_question(self, victim_id: str, question: str, language: str = "en", context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from app.assistant_engine import AssistantEngine

        lang = language if language in ("en", "hi", "mr") else "en"
        kb = self.retriever.retrieve(question, lang)
        draft = AssistantEngine(role="citizen").respond(
            question, language=lang, include_live=False,
            context=json.dumps(context, ensure_ascii=False) if context else None,
        )
        prompt = (
            f"You are AEGIS Emergency Assistant. Answer calmly, briefly, and empathetically in {lang}. "
            "Never invent rescue dispatch, locations, or medical diagnoses. "
            f"Approved guidance: {json.dumps(kb, ensure_ascii=False)}\n"
            f"User question: {question}"
        )
        llm_reply = self._call_bedrock_if_enabled(prompt)
        if llm_reply:
            answer = llm_reply
            is_mock = False
        else:
            answer = draft["answer"]
            is_mock = True

        return {
            "victim_id": victim_id,
            "answer": answer,
            "language": lang,
            "kb_id": kb["kb_id"],
            "source_type": "ai_guidance",
            "is_mock_ai": is_mock,
            "role": "citizen",
            "intent": draft.get("intent"),
            "structured": draft.get("structured"),
            "suggested_prompts": draft.get("suggested_prompts", []),
            "disclaimer": draft.get("disclaimer"),
        }
