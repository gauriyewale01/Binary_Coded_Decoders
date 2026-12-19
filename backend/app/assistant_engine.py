"""Role-aware, structured AEGIS assistant engine.

The same question must produce role-appropriate answers for a citizen, a
Super Admin, Administration staff and each operational department.  Answers
are deterministic and grounded in AEGIS workflows (so the assistant works
without any external API key); when ``GROQ_API_KEY`` is configured the
deterministic draft is optionally polished by the LLM with the same role
profile and safety constraints, falling back to the draft on any error.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

EMERGENCY_NUMBER = "112"

ROLE_LABELS = {
    "citizen": "Citizen",
    "admin": "Super Admin",
    "administration": "Administration",
    "rescue": "Rescue",
    "medical": "Medical",
    "food-resources": "Food & Resources",
    "security": "Security",
}

DEPARTMENT_ROLES = ("administration", "rescue", "medical", "food-resources", "security")


def resolve_role(principal: Any) -> str:
    """Map an authenticated Principal (or None for a public guest) to a role key."""
    if principal is None:
        return "citizen"
    role = getattr(principal, "role", "") or ""
    if role == "admin":
        return "admin"
    if role == "department":
        key = getattr(principal, "department_key", "") or ""
        if key in DEPARTMENT_ROLES:
            return key
        return "administration"
    return "citizen"


# ---------------------------------------------------------------------------
# Hazard detection
# ---------------------------------------------------------------------------
HAZARD_KEYWORDS: List[Tuple[str, Tuple[str, ...]]] = [
    ("flood", ("flood", "flooding", "water rising", "rising water", "drowning", "inundat", "बाढ़", "पूर")),
    ("fire", ("fire", "smoke", "burning", "burn", "flame", "आग", "धूर")),
    ("earthquake", ("earthquake", "collapse", "collapsed", "rubble", "trapped under", "building fell", "भूकंप")),
    ("landslide", ("landslide", "mudslide", "debris flow", "slope", "भूस्खलन")),
    ("cyclone", ("cyclone", "storm", "hurricane", "typhoon", "high wind", "wind", "तूफान")),
    ("medical", ("medical", "injury", "injured", "bleeding", "bleed", "unconscious", "heart attack", "fracture", "ambulance")),
    ("security", ("security", "violence", "threat", "attack", "riot", "stampede", "suspicious", "intruder")),
    ("drought", ("drought", "heatwave", "heat wave", "water shortage", "no water")),
]


def detect_hazard(text: str) -> Optional[str]:
    q = (text or "").lower()
    for hazard, words in HAZARD_KEYWORDS:
        if any(w in q for w in words):
            return hazard
    return None


def _has(q: str, *words: str) -> bool:
    return any(w in q for w in words)


def detect_intent(question: str) -> Tuple[str, Optional[str]]:
    q = " " + re.sub(r"\s+", " ", (question or "").lower()).strip() + " "
    hazard = detect_hazard(question)
    if _has(q, "what can you do", "who are you", "capabilities", "what questions", "how can you help") or re.match(r"^\s*(hello|hi|hey|namaste|namaskar)\b", q):
        return "help", hazard
    if _has(q, "satellite", "imagery", "before and after", "before/after", "change map", "remote sensing", "copernicus"):
        return "satellite", hazard
    if _has(q, " how do i report", " how to report", " report an emergency", " submit a report", " file a report", " report status", "what happens after i report", "after i submit", "my report"):
        return "reporting", hazard
    if _has(q, "battery", "power bank", "phone charge", "phone dying", "low charge", "save battery", "charging"):
        return "battery", hazard
    if _has(q, " send sos", " use sos", " sos button", "how do i sos", "emergency button", "press sos", "activate sos"):
        return "sos", hazard
    if _has(q, "relief cent", "shelter", "nearest camp", "assistance", "where can i get", "food packet", "drinking water", "blanket"):
        return "relief", hazard
    if _has(q, "family", "missing person", "missing relative", "missing member"):
        return "family", hazard
    if _has(q, "dispatch", "deploy", "assign team", "assign a team", "send a team", "send team", "allocate team", "which team"):
        return "dispatch", hazard
    if _has(q, "coordinat", "help request", "joint operation", "department chat", "interdepartmental", "work with other department", "support from"):
        return "coordination", hazard
    if _has(q, "verify", "verification", "unverified", "confirm the report", "authenticat", "approve", "approval"):
        return "verification", hazard
    if _has(q, "resource", "stock", "inventory", "shortage", "ration", "supplies", "supply", "food", "water") and not hazard:
        return "resources", hazard
    if hazard and _has(q, "emergency", "what action", "what actions", "what should", "what do", "what to do", "steps", "action", "should be taken", "respond", "immediate", "right now", "help me", "safe", "safety", "first aid"):
        return "emergency_actions", hazard
    if _has(q, "what action", "what actions", "actions should", "what should be done", "what should i do", "what to do", "what should we do", "steps to take", "how to respond", "response steps", "emergency actions", "what do we do"):
        return "emergency_actions", hazard
    if _has(q, "status", "situation", "summary", "overview", "latest", "how many", "current incident", "active incident", "what is happening", "sitrep"):
        return "status", hazard
    if _has(q, "where is", "which page", "which menu", "how do i", "how to", "navigate", "open the", "find the", "module", "section"):
        return "navigation", hazard
    if hazard and _has(q, "emergency", "danger", "trapped", "injured", "injured", "help", "now", "safe", "safety", "rescue me"):
        return "emergency_actions", hazard
    if _has(q, "emergency", "disaster", "incident", "sos", "alert"):
        return "emergency_actions", hazard
    return "general", hazard


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------
def _resp(
    title: str,
    summary: str,
    steps: Optional[List[str]] = None,
    sections: Optional[List[Dict[str, Any]]] = None,
    do_not: Optional[List[str]] = None,
    next_questions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return {
        "title": title,
        "summary": summary,
        "steps": steps or [],
        "sections": sections or [],
        "do_not": do_not or [],
        "next_questions": next_questions or [],
    }


def _render(structured: Dict[str, Any]) -> str:
    parts: List[str] = []
    if structured.get("title"):
        parts.append(structured["title"])
    if structured.get("summary"):
        parts.append(structured["summary"])
    steps = structured.get("steps") or []
    if steps:
        parts.append("\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)))
    for sec in structured.get("sections") or []:
        heading = sec.get("heading") or ""
        items = sec.get("items") or []
        if not items:
            continue
        block = (heading + ":\n" if heading else "") + "\n".join(f"• {item}" for item in items)
        parts.append(block)
    do_not = structured.get("do_not") or []
    if do_not:
        parts.append("Do not:\n" + "\n".join(f"• {item}" for item in do_not))
    return "\n\n".join(parts).strip()


# ---------------------------------------------------------------------------
# Citizen content
# ---------------------------------------------------------------------------
CITIZEN_HAZARDS: Dict[str, Dict[str, Any]] = {
    "flood": _resp(
        "Flood emergency — immediate actions for you",
        "Your safety comes first. Follow these steps in order. AEGIS SOS shares your location with responders, but it does not replace calling 112.",
        [
            "Move to the highest safe floor or higher ground now — only if the path is dry and safe.",
            "Do not walk, swim or drive through floodwater. 15 cm of moving water can knock you down and 30 cm can carry a car.",
            "If water reaches sockets or appliances, do not touch them. Turn off electricity or gas at the main switch only if you can reach it while dry.",
            "Take a go-bag if it is within reach: drinking water, medicines, torch, phone and power bank, ID documents in a waterproof bag.",
            "Tap SOS in AEGIS (or open Report Emergency) to send your exact location and what is happening, and call 112.",
            "Stay away from rivers, drains, power lines and fallen poles. Follow official evacuation routes and relief-centre instructions only.",
            "While waiting for help, move to a visible dry place, conserve phone battery and keep the phone reachable.",
        ],
        [
            {"heading": "While you wait for responders", "items": [
                "Stay calm, stay together with family members and keep children away from water.",
                "Keep a torch or phone light handy and signal from a window or roof if it is safe.",
                "If you have a medical condition or medication, keep it with you and tell responders when they arrive.",
            ]},
            {"heading": "Use AEGIS right now", "items": [
                "SOS page: share GPS location with one tap.",
                "Report Emergency: add description, landmark and severity if you can do so safely.",
                "Family Assistance: report a missing family member.",
                "Requests/History: track updates to your reports and SOS.",
            ]},
        ],
        [
            "Do not re-enter a flooded building or area until authorities say it is safe.",
            "Do not use lifts during a flood or power outage.",
            "Do not touch electrical equipment or downed wires in or near water.",
            "Do not spread unverified information or locations.",
        ],
        [
            "What should I do if I am trapped on a roof?",
            "How do I send an SOS with my location?",
            "What should I carry in an evacuation go-bag?",
        ],
    ),
    "fire": _resp(
        "Fire or smoke emergency — immediate actions for you",
        "Get out first, then alert responders. Follow these steps in order and call 112 if life is at risk.",
        [
            "Leave the building immediately by the nearest safe exit if you can do so without crossing fire or heavy smoke.",
            "Stay low under smoke and cover your nose and mouth with a cloth if possible.",
            "Do not use lifts. Use the stairs.",
            "Once outside, move to a safe assembly point and call 112; use AEGIS SOS to share your location.",
            "If trapped and unable to escape, close doors between you and the smoke, seal door gaps with cloth, and signal from a window.",
            "Give way to firefighters and never block access routes.",
            "Do not re-enter the building for belongings or pets.",
        ],
        [
            {"heading": "If someone is injured or unconscious", "items": [
                "Do not move a person with a suspected spine injury unless there is immediate danger.",
                "Call 112 and request medical help; record injuries in the AEGIS report if safe.",
            ]},
            {"heading": "Use AEGIS now", "items": [
                "SOS page: share your live location and emergency type (fire).",
                "Report Emergency: add nearby landmark and what is burning.",
            ]},
        ],
        [
            "Do not attempt to fight a spreading fire or a gas fire.",
            "Do not open a door that is hot to the touch — fire may be on the other side.",
            "Do not re-enter a burning or smoke-filled building.",
        ],
        [
            "What should I do if I am trapped by smoke?",
            "How do I send an SOS?",
            "Where is the nearest relief centre?",
        ],
    ),
    "earthquake": _resp(
        "Earthquake or collapse emergency — immediate actions for you",
        "Drop, Cover and Hold On during shaking. After shaking stops, move carefully and report your location.",
        [
            "During shaking: Drop to hands and knees, cover your head and neck under a sturdy table or against an inside wall, and Hold On.",
            "Away from shelter, crouch near an interior wall away from windows, shelves and heavy furniture.",
            "If outdoors, move away from buildings, walls, poles and overhead lines.",
            "When shaking stops, check for injuries and safely exit if the structure is damaged. Use stairs, not lifts.",
            "Use AEGIS SOS or Report Emergency to share your location if someone is trapped or injured, and call 112.",
            "If trapped: protect your airway, avoid unnecessary movement, conserve battery and signal responders by tapping or calling.",
            "Expect aftershocks — stay in an open, safe area and avoid damaged structures.",
        ],
        [
            {"heading": "If you are trapped", "items": [
                "Cover your mouth and nose with cloth to avoid breathing dust.",
                "Signal by tapping on metal or blowing a whistle; shout only as a last resort.",
                "Keep your phone battery for emergency calls and AEGIS SOS.",
            ]},
            {"heading": "Use AEGIS now", "items": [
                "SOS page: report location and emergency type.",
                "Report Emergency: state whether people are trapped or injured and the building type.",
            ]},
        ],
        [
            "Do not enter damaged buildings or rubble to look for others.",
            "Do not light matches or flames if a gas leak is possible.",
            "Do not use lifts after an earthquake.",
        ],
        [
            "What should I do if I am trapped under rubble?",
            "How do I report a collapsed building?",
            "What should I do during an aftershock?",
        ],
    ),
    "landslide": _resp(
        "Landslide or mudslide emergency — immediate actions for you",
        "Move away from the slide path and stay alert for follow-up slides.",
        [
            "Move away from the path of the landslide to higher, stable ground if you can do so safely.",
            "Listen for rumbling, cracking trees or boulders — these can signal another slide.",
            "Do not cross debris or go near the toe of the slope.",
            "Alert neighbours and call 112; use AEGIS SOS to share your location.",
            "Report the slide using Report Emergency with the nearest landmark or road name if safe.",
            "Stay away from steep slopes and stream channels until officials say it is safe.",
        ],
        [
            {"heading": "Use AEGIS now", "items": [
                "SOS page: share your GPS location.",
                "Report Emergency: describe what was buried or blocked (road, house, vehicle).",
            ]},
        ],
        [
            "Do not return to your home near the slope until it is assessed safe.",
            "Do not ignore unusual sounds or tilting walls and poles.",
        ],
        [
            "What should I do after a landslide near my home?",
            "How do I report a blocked road?",
            "How do I send an SOS?",
        ],
    ),
    "cyclone": _resp(
        "Cyclone or storm emergency — immediate actions for you",
        "Stay indoors in a strong shelter and keep away from windows until officials say the storm is over.",
        [
            "Go to a safe room in a strong building and stay away from windows, doors and loose objects.",
            "Keep drinking water, medicines, torch, phone and documents in a waterproof bag.",
            "Turn off electricity and gas if instructed by authorities or if you notice danger signs.",
            "Avoid going outside during the eye of the storm — winds return suddenly from the opposite direction.",
            "Use AEGIS SOS if you are stranded or in danger and call 112.",
            "Follow official evacuation and relief-centre announcements; do not trust unverified messages.",
        ],
        [
            {"heading": "Use AEGIS now", "items": [
                "Notifications: check official announcements.",
                "SOS page: share your location if trapped or injured.",
                "Public Map: view published safe locations and alerts.",
            ]},
        ],
        [
            "Do not go out to look at the storm or move fallen power lines.",
            "Do not enter damaged buildings.",
            "Do not spread unverified warnings.",
        ],
        [
            "What should I do if the storm is still raging?",
            "Where is the nearest relief centre?",
            "How do I report a fallen tree or blocked road?",
        ],
    ),
    "medical": _resp(
        "Medical emergency — immediate actions for you",
        "Call 112 for critical medical emergencies and use AEGIS SOS to send your exact location to responders.",
        [
            "Call 112 immediately if the person is unconscious, not breathing, has chest pain, severe bleeding or a road accident injury.",
            "Use AEGIS SOS (emergency type: medical) to share your GPS location, what happened and the number of injured people.",
            "For severe external bleeding, apply firm direct pressure with clean material if it is safe to do so.",
            "Do not move a person with a suspected spinal or neck injury unless there is immediate danger.",
            "Keep the person warm, and do not give food, drink or medication to someone who is unconscious or confused.",
            "Stay with the person, keep their airway clear, and follow instructions from the emergency dispatcher.",
        ],
        [
            {"heading": "Use AEGIS now", "items": [
                "SOS page: emergency type Medical — location and description are sent to department staff.",
                "Report Emergency: add details for follow-up if the person is not in immediate danger.",
                "Requests/History: track the status of your report.",
            ]},
        ],
        [
            "Do not move seriously injured people unless they are in immediate danger.",
            "Do not give food, drink or medicine to an unconscious person.",
            "Do not put yourself in danger while helping.",
        ],
        [
            "How do I request an ambulance?",
            "What should I do for heavy bleeding?",
            "How do I send an SOS?",
        ],
    ),
    "security": _resp(
        "Security threat — immediate actions for you",
        "Move away from the threat and get to a safe place. Call 112 or use AEGIS SOS when it is safe to do so.",
        [
            "Move away from the danger to a secure place if you can do so without being seen or exposed.",
            "Stay quiet, lock or barricade the door if safe, and keep away from windows.",
            "Use AEGIS SOS (emergency type: Security threat) or call 112 when it is safe to make contact.",
            "Do not confront the person or try to intervene.",
            "Share only your location and observable facts — not rumours — with responders.",
            "Follow instructions from police and security personnel when they arrive.",
        ],
        [
            {"heading": "Use AEGIS now", "items": [
                "SOS page: share your GPS location discreetly when safe.",
                "Report Emergency: describe people, location and immediate risk after you are safe.",
            ]},
        ],
        [
            "Do not approach the threatening person or a crowd incident.",
            "Do not share unverified information publicly.",
            "Do not reveal your location publicly.",
        ],
        [
            "How do I send a silent SOS?",
            "How do I report a suspicious object?",
            "Where do I check official alerts?",
        ],
    ),
    "drought": _resp(
        "Drought or heat emergency — immediate actions for you",
        "Protect your health and water supply, and use AEGIS for relief requests and official updates.",
        [
            "Drink clean water regularly; move to the coolest room and avoid outdoor work in peak heat.",
            "Check on elderly neighbours, children and people who are ill or alone.",
            "Store drinking water safely and do not use unsafe or contaminated water.",
            "Use AEGIS Relief/Assistance or Report Emergency to request water or food support if supplies are running out.",
            "Watch for heat exhaustion or heat stroke signs and call 112 for confusion, collapse or high fever.",
            "Follow official water-use and relief-distribution announcements in Notifications.",
        ],
        [
            {"heading": "Use AEGIS now", "items": [
                "Assistance: find relief centres and official contacts.",
                "Report Emergency: request water, medical or livestock assistance.",
                "Notifications: read official announcements.",
            ]},
        ],
        [
            "Do not drink water of unknown safety.",
            "Do not go out during peak heat without need.",
            "Do not exhaust emergency water supplies for non-essential use.",
        ],
        [
            "Where can I get drinking water?",
            "What are the signs of heat stroke?",
            "How do I request relief supplies?",
        ],
    ),
}

CITIZEN_GENERIC_EMERGENCY = _resp(
    "Emergency — immediate actions for you",
    "Your safety comes first. Follow these steps in order. For immediate danger call 112; AEGIS SOS shares your location with responders but does not replace an emergency call.",
    [
        "Move away from the immediate danger to a safe place if you can do so without risking injury.",
        "Call 112 for immediate danger, and tap SOS in AEGIS to send your exact GPS location and the emergency type.",
        "If anyone is injured, request medical help and do not move seriously injured people unless they are in immediate danger.",
        "Tell someone trustworthy where you are going and stay reachable by phone; conserve battery.",
        "Follow instructions from authorised responders and official announcements only.",
        "Report the emergency through Report Emergency with location, what happened and how many people are affected, if it is safe to do so.",
    ],
    [
        {"heading": "Use AEGIS right now", "items": [
            "SOS page: one-tap emergency alert with GPS location.",
            "Report Emergency: submit a detailed report with category, severity and landmark.",
            "Notifications: check official announcements from the response authority.",
            "Assistance: find relief centres and official contacts.",
        ]},
        {"heading": "While you wait for help", "items": [
            "Stay calm and stay with family or neighbours.",
            "Keep your phone reachable and conserve battery.",
            "Move to a visible place where responders can reach you.",
        ]},
    ],
    [
        "Do not re-enter an unsafe area.",
        "Do not spread unverified information.",
        "Do not ignore official evacuation instructions.",
    ],
    [
        "What should I do in a flood right now?",
        "How do I send an SOS?",
        "What happens after I report an emergency?",
    ],
)


def _citizen_response(intent: str, hazard: Optional[str], question: str) -> Dict[str, Any]:
    if intent == "emergency_actions":
        if hazard and hazard in CITIZEN_HAZARDS:
            return CITIZEN_HAZARDS[hazard]
        return CITIZEN_GENERIC_EMERGENCY

    if intent == "battery":
        return _resp(
            "Saving phone battery and preparing to evacuate (citizen)",
            "Conserve battery so you can call 112 and use AEGIS SOS, and keep essentials ready if you must evacuate.",
            [
                "Lower screen brightness, shorten screen timeout and close unused apps.",
                "Turn off Bluetooth, Wi-Fi, hotspot and vibration; keep mobile data on only when needed.",
                "Use text/SMS or AEGIS Report Emergency instead of long calls when battery is very low; keep the phone for emergency calls to 112 and SOS.",
                "Carry a charged power bank and charging cable if available.",
                "Pack drinking water, medicines, a torch, ID/important documents in a waterproof bag and essential contact numbers written on paper.",
                "Share your location with family and tell them where you are heading before leaving.",
                "Follow official evacuation routes and relief-centre instructions only.",
            ],
            [
                {"heading": "Use AEGIS now", "items": [
                    "SOS page: sends your GPS location in one message when battery is low.",
                    "Report Emergency: record your situation and location so responders have it even if the phone dies.",
                    "Requests/History: check updates when you can recharge or borrow a phone.",
                ]},
            ],
            [
                "Do not let the battery run flat before sending your location.",
                "Do not make non-essential calls or scroll social media on a low battery.",
            ],
            ["What should I do in a flood right now?", "How do I send an SOS?", "How do I report an emergency?"],
        )

    if intent == "sos":
        return _resp(
            "How to send an SOS in AEGIS (citizen)",
            "An SOS is an emergency alert that sends your GPS location to authorised department staff. It confirms receipt only — it does not confirm dispatch.",
            [
                "Sign in (or stay on a public citizen page) and tap the red SOS button in the top bar or sidebar.",
                "Allow location access when prompted; if GPS is unavailable, open the SOS page and enter your location or use Report Emergency with the map.",
                "Choose the emergency type (flood, fire, medical, earthquake, security threat, other) and add a short description.",
                "Submit the SOS. Keep the reference ID shown on screen.",
                "Call 112 as well for immediate danger — AEGIS does not dial emergency services for you.",
                "Open Requests/History to see status updates, and Notifications for a receipt.",
            ],
            [
                {"heading": "What happens next", "items": [
                    "Department staff see the SOS in their queue and review it.",
                    "Your receipt confirms the alert was recorded; dispatch is confirmed only when an authorised team updates the status.",
                    "You immediately receive safety guidance on screen while your SOS is reviewed.",
                ]},
            ],
            [
                "Do not wait for an AEGIS response before calling 112 in immediate danger.",
                "Do not submit a test SOS — it uses responder attention.",
            ],
            ["How do I report an emergency with more detail?", "What happens after I submit SOS?", "Where do I see my SOS status?"],
        )

    if intent == "reporting":
        return _resp(
            "How to report an emergency in AEGIS (citizen)",
            "Use Report Emergency for a detailed report and SOS for immediate danger. Receipt is confirmed by the backend; dispatch is a separate authorised step.",
            [
                "Open Report Emergency from the sidebar or the citizen dashboard quick action.",
                "Choose the category/hazard type, severity and a clear description of what happened.",
                "Share your location — allow GPS or pick the location on the map, and add a nearby landmark.",
                "Submit the report and note the reference ID (for example AEGIS-…).",
                "Track it under Requests/History; you will receive a receipt notification in Notifications.",
                "For immediate danger also tap SOS and call 112.",
            ],
            [
                {"heading": "What happens to your report", "items": [
                    "Administration reviews new reports and routes them to the responsible department.",
                    "Status moves from New/Reported to Assigned/In Progress as staff act on it.",
                    "You can ask the assistant about your report or check Requests/History at any time.",
                ]},
            ],
            ["Do not include unnecessary personal details of other people.", "Do not submit duplicate reports unless the situation changes."],
            ["How do I send an SOS?", "How do I track my report status?", "How do I report a missing family member?"],
        )

    if intent == "family":
        return _resp(
            "Reporting a missing or separated family member",
            "Use Family Assistance to share the details authorised staff need to help locate your family member safely.",
            [
                "Open Family Assistance from the citizen menu.",
                "Enter your full name and a contact number responders can reach.",
                "Enter the family member's name, last known location and useful identifying details (avoid unnecessary sensitive data).",
                "Submit the request and keep the reference ID.",
                "Check Notifications and the Victim Assistant updates; wait for verified information before travelling.",
                "For immediate danger to the missing person, also call 112 or use SOS with your location.",
            ],
            [
                {"heading": "Safety and privacy", "items": [
                    "Do not post personal details publicly or travel to an unverified location alone.",
                    "An update is only reliable when its verification status is shown as verified by authorised personnel.",
                ]},
            ],
            ["Do not share OTPs, bank details or identity documents with unofficial helpers."],
            ["How do I check updates about my family member?", "Where is the nearest relief centre?", "What should I do in a flood right now?"],
        )

    if intent == "relief":
        return _resp(
            "Finding relief, shelter and assistance (citizen)",
            "Check the official assistance pages for verified relief centres, announcements and contacts.",
            [
                "Open Assistance from the citizen menu to see relief centres, shelter capacity and official contacts.",
                "Check Notifications for official announcements about food, water and shelter distribution.",
                "Open the Public Map to view published safe locations and incident areas.",
                "When you arrive at a centre, register with the camp coordinator so your family can be traced.",
                "If you cannot reach a centre and are in danger, use SOS and call 112.",
            ],
            [
                {"heading": "What to carry if you must evacuate", "items": [
                    "Drinking water, medicines, torch, phone and power bank, ID and important documents in a waterproof bag.",
                    "Keep children and elderly family members with you and register together at the centre.",
                ]},
            ],
            ["Do not rely on unverified social-media locations.", "Do not enter a relief centre that has not been announced by authorities."],
            ["What should I do in a flood right now?", "How do I request relief supplies?", "How do I report a missing family member?"],
        )

    if intent == "status":
        return _resp(
            "Checking your report and SOS status (citizen)",
            "Use Requests/History and Notifications to see authorised updates to your reports.",
            [
                "Open Requests/History from the citizen menu.",
                "Open a report to see its current status and history.",
                "Check Notifications for receipts and official announcements.",
                "Ask the Victim Assistant page for contextual next steps based on your latest report or SOS.",
            ],
            [
                {"heading": "Status meanings", "items": [
                    "New / Reported — the report is recorded and awaits review by Administration.",
                    "Assigned / In Progress — a department has taken it up.",
                    "Resolved — responders or staff have closed the request.",
                    "Receipt is not confirmation that a team was dispatched; dispatch is shown only when an authorised team updates it.",
                ]},
            ],
            [],
            ["What happens after I report an emergency?", "How do I send an SOS?", "What should I do in a flood right now?"],
        )

    if intent == "help":
        return _resp(
            "AEGIS Citizen Assistant — how I can help",
            "I give you practical safety steps and guide you through the AEGIS citizen portal. In immediate danger, call 112 and use SOS.",
            [
                "Ask what to do in a flood, fire, earthquake, landslide, cyclone or medical emergency and get step-by-step actions.",
                "Ask how to send an SOS, report an emergency, track your request or report a missing family member.",
                "Ask where to find relief centres, official announcements and your report history.",
            ],
            [
                {"heading": "Your citizen modules", "items": [
                    "Dashboard (/citizen) — overview and quick actions.",
                    "SOS (/citizen/sos) — emergency alert with GPS location.",
                    "Report Emergency (/report) — detailed incident report.",
                    "Requests/History (/citizen/history) — track your reports.",
                    "Public Map (/citizen/map) — published incidents and safe areas.",
                    "Family Assistance (/citizen/family) — missing/separated family reports.",
                    "AI Assistant (/citizen/assistant) — proactive safety guidance.",
                    "Assistance (/assistance) — relief centres and announcements.",
                    "Notifications (/citizen/notifications) — official alerts and receipts.",
                    "Profile (/citizen/profile) — account details.",
                ]},
            ],
            [],
            ["What should I do in a flood right now?", "How do I send an SOS?", "How do I report an emergency?"],
        )

    if intent == "satellite":
        return _resp(
            "About satellite monitoring (citizen)",
            "Satellite analysis gives area-level disaster observations such as flood extent or burn severity. It cannot identify individual trapped people.",
            [
                "Use published official alerts and the Public Map for citizen-facing information.",
                "If you need help, use SOS or Report Emergency with your exact location.",
                "Satellite results shown to authorities are preliminary indicators and require field verification.",
            ],
            [],
            ["Do not wait for satellite confirmation to call 112 or send SOS."],
            ["What should I do in a flood right now?", "How do I send an SOS?"],
        )

    if intent == "navigation":
        return _resp(
            "Finding your way around AEGIS (citizen)",
            "Your citizen menu covers reporting, SOS, assistance, family support and guidance.",
            [
                "Dashboard: /citizen — overview, quick actions and SOS.",
                "SOS: /citizen/sos — immediate emergency alert.",
                "Report Emergency: /report — detailed report form.",
                "Requests/History: /citizen/history — your reports and statuses.",
                "Public Map: /citizen/map — published incidents and alerts.",
                "Family Assistance: /citizen/family — missing family requests.",
                "AI Assistant: /citizen/assistant — proactive safety guidance and chat.",
                "Assistance: /assistance — relief centres and announcements.",
                "Notifications: /citizen/notifications — official updates.",
            ],
            [],
            [],
            ["How do I send an SOS?", "What should I do in a flood right now?", "How do I report an emergency?"],
        )

    return _resp(
        "AEGIS Citizen Assistant",
        "I give practical safety guidance and explain AEGIS citizen workflows. I do not have live operational data for general questions and I never claim that responders were dispatched.",
        [
            "Tell me the hazard or emergency (flood, fire, earthquake, landslide, cyclone, medical, security) and I will give step-by-step actions.",
            "Ask how to send an SOS, report an emergency, track a request or find relief.",
            "In immediate danger, call 112 and use SOS — do not wait.",
        ],
        [
            {"heading": "Useful things to ask", "items": [
                "What should I do in a flood right now?",
                "How do I send an SOS?",
                "What happens after I submit a report?",
            ]},
        ],
        [],
        ["What should I do in a flood right now?", "How do I send an SOS?", "How do I report an emergency?"],
    )


# ---------------------------------------------------------------------------
# Staff roles
# ---------------------------------------------------------------------------
STAFF_ROLES: Dict[str, Dict[str, Any]] = {
    "admin": {
        "label": "Super Admin",
        "scope": "cross-department oversight, approvals and final coordination",
        "modules": [
            "Control Room Dashboard: /department",
            "Incident Management: /department/incidents",
            "SOS Management: /department/sos",
            "Live Disaster Map: /department/map",
            "Satellite Monitoring: /department/satellite",
            "Administration AI: /department/ai",
            "Interdepartmental Coordination: /department/shared-operations (Help Requests, Department Chat, Joint Operations, Shared Resources)",
            "Department Assignments: /department/assignments",
            "Teams: /department/teams · Organizations: /department/organizations",
            "Evacuation Management: /department/evacuation",
            "User Approvals: /approvals",
            "Notifications: /department/notifications · Reports & Analytics: /department/analytics · Audit History: /department/audit",
            "My Profile: /department/profile · Settings: /department/settings",
        ],
        "prompts": [
            "Summarise the current emergency situation",
            "What actions should be assigned to each department in this emergency?",
            "How do I verify a critical incident?",
            "How do I open a joint operation?",
        ],
        "emergency": _resp(
            "Emergency response — Super Admin control-room checklist",
            "As Super Admin you coordinate the whole response. Confirm facts, assign the lead department, then track the closure — and never claim an action happened until the backend confirms it.",
            [
                "Open Control Room Dashboard → Incident Management and SOS Management; review new and critical reports, confirm severity, location, duplicates and age.",
                "Verify the report against field updates, department records and satellite indicators; mark whether it is unverified or confirmed before escalation.",
                "Assign the lead department in Department Assignments, then notify the department and check acknowledgement in Notifications.",
                "If multiple departments are required, create a Joint Operation and a Help Request route in Interdepartmental Coordination so Rescue, Medical, Food & Resources and Security see the same plan.",
                "Monitor the Live Disaster Map, Satellite Monitoring before/after imagery and each department's AI summary; chase delayed or unacknowledged assignments.",
                "Approve pending registration requests in /approvals so the right staff can act, and use Audit History to record accountability.",
                "Update incident status as teams report and close with an Operation Closure summary only after field confirmation.",
            ],
            [
                {"heading": "What each department does in this emergency", "items": [
                    "Rescue — rescue dispatch, team assignment, field extraction updates.",
                    "Medical — triage, hospital bed availability, ambulances, blood bank, transfers.",
                    "Food & Resources — demand assessment, stock, allocations, distribution and deliveries.",
                    "Security — perimeter, crowd control, evacuation routes and access for other teams.",
                    "Administration — intake review, routing, approvals and audit trail.",
                ]},
                {"heading": "Escalation rules", "items": [
                    "Critical incidents and SOS alerts take precedence over routine reports.",
                    "Escalate unacknowledged critical SOS to the department head and log the escalation.",
                    "Keep victim PII out of shared channels; authorised staff only.",
                ]},
            ],
            [
                "Do not state that a team was dispatched until the assignment/field update confirms it.",
                "Do not approve or close an incident without an authorised department's confirmation.",
                "Do not share victim personal information outside authorised records.",
            ],
            ["Which incidents are still unassigned?", "How do I create a joint operation?", "Show the current situation summary"],
        ),
        "dispatch": _resp(
            "Dispatching and assigning departments (Super Admin)",
            "Super Admin assigns a lead department and coordinates through shared operations; the receiving department dispatches its own field teams.",
            [
                "Open Department Assignments (/department/assignments) and pick the incident and responsible department.",
                "Add priority, location and the support required; save the assignment so it is recorded and notified.",
                "Notify the department through Notifications and confirm acknowledgement; use Department Chat or Help Requests for details.",
                "Open a Joint Operation when two or more departments must work together, and invite all participants.",
                "Track progress in Incident Management and accept closure only after a field update confirms completion.",
            ],
            [
                {"heading": "Fast paths", "items": [
                    "Single department → direct assignment on /department/assignments.",
                    "Multi-department → Joint Operations tab in /department/shared-operations.",
                    "Field verification needed → request a Field Update from the assigned department.",
                ]},
            ],
            ["Do not bypass department authority by messaging field teams directly.", "Do not mark dispatch complete without backend confirmation."],
            ["How do I coordinate multiple departments?", "Show the current situation summary", "How do I verify an incident?"],
        ),
        "coordination": _resp(
            "Interdepartmental coordination (Super Admin)",
            "Use the shared operations workspace to route requests, chat in channels and run joint operations with a single source of truth.",
            [
                "Open Interdepartmental Coordination (/department/shared-operations).",
                "Help Requests tab: create a request with receiving department, incident, priority, location and support type.",
                "Department Chat tab: pick the coordination channel (general, incident operations, resource coordination, medical support, field updates).",
                "Joint Operations tab: create the operation, invite participating departments and move the status Planning → Active → Completed.",
                "Shared Resources tab: review centrally stored resource records and availability.",
                "Track responses and notifications; escalate delays to the department head.",
            ],
            [
                {"heading": "Best practice", "items": [
                    "Everything operational should link to the incident ID where available.",
                    "Use notifications for decisions and audit history for accountability.",
                ]},
            ],
            ["Do not post sensitive personal data in department channels."],
            ["How do I create a joint operation?", "Try a cross-department emergency simulation plan", "Show the current situation summary"],
        ),
        "resources": _resp(
            "Resources, stock and shortages (Super Admin)",
            "Use the shared resource registry and department records; never invent quantities — figures come from live authorised records only.",
            [
                "Open Shared Resource Monitoring in /department/shared-operations (Shared resources tab) to see centrally stored records.",
                "Check Resource Monitoring (/department/resources) for department-reported inventory, needs and shortages.",
                "Ask the responsible department to submit or update its own records; Administration can review and approve.",
                "Route inter-departmental shortages through Help Requests.",
                "Verify the owning department and last-updated time before relying on a quantity.",
            ],
            [
                {"heading": "Who owns what", "items": [
                    "Food & Resources owns food, water, shelter and relief supplies.",
                    "Medical owns hospitals, ambulances, beds, blood and medical supplies.",
                    "Rescue owns teams, equipment, boats and extraction gear.",
                    "Security owns access, crowd and perimeter resources.",
                ]},
            ],
            ["Do not commit a quantity that is not in a current authorised record."],
            ["Show the current situation summary", "How do I coordinate multiple departments?", "How do I request support from another department?"],
        ),
        "verification": _resp(
            "Verifying incidents and approving accounts (Super Admin)",
            "Verify evidence before escalation and approve account registrations through the hierarchy.",
            [
                "Open Incident Management and select the incident; read the original description, reporter and timestamp.",
                "Compare with field updates, department records and satellite indicators; note what is confirmed versus unverified.",
                "If evidence is missing, request a Field Update or verification from the responsible department.",
                "Update the incident status so other teams see the verified position; add an audit note where supported.",
                "For staff accounts, open User Approvals (/approvals) and approve or reject requests routed to Super Admin.",
            ],
            [
                {"heading": "What counts as verification", "items": [
                    "Citizen reports are unverified until confirmed by field staff or official sources.",
                    "Satellite indicators are preliminary and require field verification.",
                    "Verified records should carry author, time and location where available.",
                ]},
            ],
            ["Do not treat an unverified citizen report as confirmed fact.", "Do not approve an account that lacks the required verification details."],
            ["How do I dispatch a department?", "Show the current situation summary", "How do I run a satellite analysis?"],
        ),
        "status": _resp(
            "Current situation summary (Super Admin)",
            "Review the live dashboard, incidents and SOS queues for the authoritative picture; the snapshot below is read directly from AEGIS at the time of your question.",
            [
                "Open Control Room Dashboard (/department) for active, critical and SOS counts.",
                "Open Incident Management (/department/incidents) and SOS Management (/department/sos) for individual records.",
                "Open Reports & Analytics (/department/analytics) for trends and Audit History (/department/audit) for accountability.",
                "Ask Administration AI (/department/ai) for a consolidated summary with data gaps and priority incidents.",
            ],
            [],
            ["Do not rely on stale figures copied into chat — always confirm on the live pages."],
            ["What actions should be assigned to each department?", "Which incidents are unassigned?", "How do I verify an incident?"],
        ),
        "satellite": _resp(
            "Satellite monitoring and severity (Super Admin)",
            "Satellite analysis provides area-level before/after imagery and a computed severity indicator; always validate with field teams before operational decisions.",
            [
                "Open Satellite Monitoring (/department/satellite).",
                "Choose the disaster type, area (bbox or point + radius) and fixed before/after dates or a recent rolling window.",
                "Run the analysis and wait for the job to complete; the page refreshes automatically.",
                "Review the Before and After previews side by side, the change map and the computed disaster severity with its affected-area basis.",
                "Treat the severity as a preliminary screening indicator, not an official damage figure; confirm with field reports before assigning resources.",
            ],
            [
                {"heading": "What the severity means", "items": [
                    "Severity is computed from the affected share of valid analysed pixels for the selected disaster type.",
                    "Cloudy optical imagery falls back to Sentinel-1 SAR for flood only; other disasters report when conditions are unsuitable.",
                ]},
            ],
            ["Do not use satellite imagery to identify individual trapped people.", "Do not publish preliminary satellite maps as confirmed damage boundaries."],
            ["Show the current situation summary", "What actions should be assigned to each department?", "How do I verify an incident?"],
        ),
        "navigation": _resp(
            "AEGIS modules (Super Admin)",
            "Use these routes to move between control-room modules.",
            [],
            [{"heading": "Module map", "items": None}],  # filled by caller using role modules
            [],
            ["Show the current situation summary", "How do I dispatch a department?", "How do I view satellite monitoring?"],
        ),
        "default": _resp(
            "AEGIS Super Admin Assistant",
            "I explain AEGIS control-room workflows, coordination steps and how to use live data. I never invent live figures, dispatch teams or approve actions.",
            [
                "Tell me what you need to coordinate: incident review, department assignment, joint operations, resources, approvals or satellite monitoring.",
                "I can outline the exact AEGIS pages and the checks required before an action is confirmed.",
                "For live figures, open the linked module or ask for the current situation summary.",
            ],
            [],
            ["Do not treat assistant text as an authorisation to dispatch, approve or close."],
            ["Show the current situation summary", "What actions should be assigned to each department?", "How do I verify an incident?"],
        ),
    },
    "administration": {
        "label": "Administration",
        "scope": "control-room intake, routing, coordination and approvals",
        "modules": [
            "Control Room Dashboard: /department",
            "Incident Management: /department/incidents",
            "SOS Management: /department/sos",
            "Live Disaster Map: /department/map",
            "Satellite Monitoring: /department/satellite",
            "Administration AI: /department/ai",
            "Interdepartmental Coordination: /department/shared-operations",
            "Department Assignments: /department/assignments · Teams: /department/teams · Organizations: /department/organizations",
            "Evacuation Management: /department/evacuation",
            "User Approvals: /approvals",
            "Notifications: /department/notifications · Reports & Analytics: /department/analytics · Audit History: /department/audit",
            "My Profile: /department/profile · Settings: /department/settings",
        ],
        "prompts": [
            "What actions should be taken in this emergency?",
            "Which incidents need routing to a department?",
            "How do I verify a report before routing it?",
            "How do I record a coordination request?",
        ],
        "emergency": _resp(
            "Emergency response — Administration coordination actions",
            "Administration is the control-room intake and routing point. Confirm the report, route it to the correct department and keep the coordination record accurate.",
            [
                "Open Incident Management (/department/incidents) and SOS Management (/department/sos); review new reports in order of severity and age.",
                "Check duplicates and confirm the location and hazard category on the Live Disaster Map; mark what is unverified.",
                "Route the incident to the responsible department on Department Assignments and notify the department so they can acknowledge.",
                "Open a Help Request or Joint Operation in Interdepartmental Coordination if multiple departments must act together.",
                "Publish or check official notifications/announcements so citizens get consistent guidance.",
                "Track acknowledgement and field updates; escalate unacknowledged critical cases to the Super Admin.",
                "Process pending account approvals in /approvals so needed staff can sign in, and keep the audit trail complete.",
            ],
            [
                {"heading": "Department routing guide", "items": [
                    "Rescue — trapped people, evacuation, search and extraction.",
                    "Medical — injuries, ambulance, hospital capacity and transfers.",
                    "Food & Resources — food, drinking water, shelter and relief supplies.",
                    "Security — access control, crowd, threats and evacuation routes.",
                    "Administration — intake verification, approvals, coordination records and announcements.",
                ]},
            ],
            [
                "Do not claim a team was dispatched until the department confirms it.",
                "Do not approve accounts or incidents outside your authority.",
                "Do not disclose victim personal details in shared channels.",
            ],
            ["Which incidents are unassigned?", "How do I verify a report?", "How do I record a help request?"],
        ),
        "dispatch": _resp(
            "Routing incidents to departments (Administration)",
            "Administration routes reports to the right department; the department dispatches its own teams.",
            [
                "Open Department Assignments (/department/assignments).",
                "Select the incident, responsible department, priority and required support, then save.",
                "Confirm the department was notified and check acknowledgement in Notifications.",
                "Use Department Chat or Help Requests for additional details, and a Joint Operation for multi-department work.",
                "Update the incident status as the department reports progress.",
            ],
            [],
            ["Do not assign a department outside its mandate without mentioning the reason."],
            ["How do I record a help request?", "Show the current situation summary", "How do I verify a report?"],
        ),
        "coordination": _resp(
            "Interdepartmental coordination (Administration)",
            "Use the shared operations workspace to record help requests, department chat and joint operations.",
            [
                "Open Interdepartmental Coordination (/department/shared-operations).",
                "Help Requests tab: state receiving department, incident, priority, location and support required.",
                "Department Chat tab: post in the correct channel and keep personal data out.",
                "Joint Operations tab: create the operation, invite departments and track status to completion.",
                "Shared Resources tab: keep central resource records current.",
                "Notify involved departments and confirm acknowledgement.",
            ],
            [],
            ["Do not use chat for emergency dispatch; use incident assignments and SOS queues."],
            ["Which incidents are unassigned?", "How do I verify a report?", "Show the current situation summary"],
        ),
        "resources": _resp(
            "Resources and relief records (Administration)",
            "Check the shared registry and department-owned records; only current authorised records are reliable.",
            [
                "Open Shared resources in /department/shared-operations.",
                "Review Resource Monitoring (/department/resources) for department-reported stock, needs and shortages.",
                "Route shortages to the owning department through Help Requests.",
                "Confirm the owning department and last update time before using a figure.",
                "Ask the owning department to correct any record that is stale.",
            ],
            [],
            ["Do not create resource quantities for another department without confirmation."],
            ["Which incidents are unassigned?", "How do I record a help request?", "Show the current situation summary"],
        ),
        "verification": _resp(
            "Verification and approvals (Administration)",
            "Check the report against available evidence before routing; process registrations in the approval queue.",
            [
                "Open Incident Management and read the reporter's description, location and timestamp.",
                "Compare with map, field updates and satellite indicators; note what remains unverified.",
                "Request a Field Update from the responsible department if evidence is missing.",
                "Route verified incidents with a clear priority; keep unverified ones flagged.",
                "Open User Approvals (/approvals) to process registration requests assigned to your role.",
            ],
            [
                {"heading": "Verification standard", "items": [
                    "A citizen report is unverified until confirmed by authorised staff or official sources.",
                    "Satellite results are preliminary indicators only.",
                ]},
            ],
            ["Do not mark an incident verified without supporting evidence.", "Do not approve accounts lacking required details."],
            ["Which incidents are unassigned?", "How do I record a help request?", "Show the current situation summary"],
        ),
        "status": _resp(
            "Current situation summary (Administration)",
            "Use the control-room dashboard and queues for live figures; the snapshot below is read from AEGIS when you ask.",
            [
                "Control Room Dashboard (/department) — active, critical, SOS and pending verification counts.",
                "Incident Management (/department/incidents) and SOS Management (/department/sos) — individual records.",
                "Reports & Analytics (/department/analytics) and Audit History (/department/audit).",
                "Administration AI (/department/ai) — consolidated summary and data gaps.",
            ],
            [],
            ["Do not rely on stale figures copied into chat."],
            ["Which incidents are unassigned?", "What actions should be taken in this emergency?", "How do I verify a report?"],
        ),
        "satellite": _resp(
            "Satellite monitoring and severity (Administration)",
            "Satellite Monitoring shows before/after imagery, a change map and a computed severity indicator for the selected area and disaster.",
            [
                "Open Satellite Monitoring (/department/satellite).",
                "Set disaster type, study area and before/after dates (or a rolling window).",
                "Run the analysis and open the completed job.",
                "Read the Before and After previews side by side with the computed severity and affected-area basis.",
                "Share the preliminary findings with the responsible department for field verification.",
            ],
            [],
            ["Do not treat satellite severity as official confirmed damage.", "Do not use imagery to locate individuals."],
            ["Show the current situation summary", "Which incidents are unassigned?", "How do I verify a report?"],
        ),
        "navigation": _resp(
            "AEGIS modules (Administration)",
            "Routes available to Administration staff.",
            [],
            [{"heading": "Module map", "items": None}],
            [],
            ["What actions should be taken in this emergency?", "Which incidents are unassigned?", "Show the current situation summary"],
        ),
        "default": _resp(
            "AEGIS Administration Assistant",
            "I explain Administration intake, routing, coordination and approval workflows using live AEGIS pages. I never invent data or perform actions.",
            [
                "Ask about incident intake, department routing, coordination records, approvals or notifications.",
                "I will point to the exact AEGIS page and the checks needed before an action is recorded.",
            ],
            [],
            ["Do not treat assistant text as confirmation that an action occurred."],
            ["What actions should be taken in this emergency?", "Which incidents are unassigned?", "How do I verify a report?"],
        ),
    },
    "rescue": {
        "label": "Rescue",
        "scope": "search, extraction, rescue team dispatch and field operations",
        "modules": [
            "Rescue Dashboard: /rescue",
            "Assigned Incidents: /rescue/incidents · SOS Requests: /rescue/sos · Operations Map: /rescue/map",
            "Rescue AI Briefing: /rescue/ai",
            "Team Management: /rescue/teams · Team Availability: /rescue/availability",
            "Team Assignments: /rescue/assignments · Field Updates: /rescue/field-updates",
            "Rescue Requirements: /rescue/requirements",
            "Interdepartmental Coordination: /rescue/shared-operations",
            "Organizations: /rescue/organizations · Personnel: /rescue/personnel",
            "Capabilities: /rescue/capabilities · Equipment & Resources: /rescue/equipment",
            "Reports & Analytics: /rescue/analytics · Notifications: /rescue/notifications",
            "My Profile: /rescue/profile · Settings: /rescue/settings",
        ],
        "prompts": [
            "What actions should the rescue team take in this emergency?",
            "How do I dispatch a rescue team?",
            "How do I request medical support for a casualty?",
            "Which rescue teams are available?",
        ],
        "emergency": _resp(
            "Rescue team — emergency dispatch actions",
            "Rescue leads search and extraction. Confirm the incident and location, dispatch the nearest capable team and keep field updates flowing.",
            [
                "Open Assigned Incidents (/rescue/incidents) and SOS Requests (/rescue/sos); prioritise critical incidents and check the location on the Operations Map.",
                "Check Team Availability (/rescue/availability) and match a team with the right capability and equipment (boats, ropes, cutting gear, etc.) for the hazard.",
                "Create the dispatch in Team Assignments (/rescue/assignments), noting route, access constraints and the incident ID.",
                "Brief the team on hazards, casualties and access; confirm they are en route and note the departure time.",
                "Record Field Updates (/rescue/field-updates) as the team reaches the location, extracts people and hands them over.",
                "If a casualty needs medical care, request Medical support through Help Requests (/rescue/shared-operations) or coordinate in Medical Support channel.",
                "Request Security for access/crowd control and Food & Resources for relief supplies when needed; update the incident status when extraction is complete.",
            ],
            [
                {"heading": "Safety thresholds", "items": [
                    "Do not send teams into unsafe water, unstable structures or fire without the right capability and a safe access route.",
                    "Confirm the exact location and number of people affected before committing resources.",
                    "Record handover to Medical at the scene or hospital in the field update.",
                ]},
                {"heading": "Use Rescue AI", "items": [
                    "Open Rescue AI Briefing (/rescue/ai) for the priority queue and suggested team matches (suggestions only — officer confirmation required).",
                ]},
            ],
            [
                "Do not claim a person is rescued until a field update confirms it.",
                "Do not enter water or rubble without proper equipment and backup.",
                "Do not share victim personal details outside authorised records.",
            ],
            ["How do I dispatch a rescue team?", "How do I request medical support?", "Which rescue teams are available?"],
        ),
        "dispatch": _resp(
            "Dispatching a rescue team",
            "Dispatch happens through Team Assignments once the incident, location and team capability are confirmed.",
            [
                "Open Assigned Incidents (/rescue/incidents) or SOS Requests (/rescue/sos) and select the incident.",
                "Open Team Assignments (/rescue/assignments) and choose the nearest available team from Team Availability (/rescue/availability).",
                "Confirm the team has the required capabilities and equipment (/rescue/capabilities, /rescue/equipment).",
                "Record the assignment with route, access notes and priority; notify the team leader.",
                "Track progress in Field Updates and mark the incident status only when the field confirms.",
            ],
            [
                {"heading": "Suggested team matches", "items": [
                    "Rescue AI Briefing suggests matches by availability and capability; these are suggestions, not automatic assignments.",
                ]},
            ],
            ["Do not auto-dispatch unavailable teams.", "Do not dispatch without a safe access route."],
            ["What actions should the rescue team take in this emergency?", "How do I request medical support?", "Which rescue teams are available?"],
        ),
        "coordination": _resp(
            "Requesting support from other departments (Rescue)",
            "Use Help Requests, Department Chat and Joint Operations to bring in Medical, Security, Food & Resources or Administration.",
            [
                "Open Interdepartmental Coordination (/rescue/shared-operations).",
                "Help Requests tab: select the receiving department (Medical for casualties, Security for access/crowd, Food & Resources for supplies) and include the incident ID and location.",
                "Department Chat tab: use the Incident Operations or Medical Support channel for live coordination.",
                "Joint Operations tab: create or join a joint operation when the response involves multiple departments.",
                "Track the request status until accepted and keep field updates linked to the incident.",
            ],
            [],
            ["Do not rely on chat alone for an urgent request — submit a Help Request so it is tracked."],
            ["How do I dispatch a rescue team?", "What actions should the rescue team take?", "Which rescue teams are available?"],
        ),
        "resources": _resp(
            "Rescue equipment and resource requirements (Rescue)",
            "Track equipment and raise requirements through the proper records so logistics and Administration can respond.",
            [
                "Check Equipment & Resources (/rescue/equipment) and Capabilities (/rescue/capabilities) for current availability.",
                "Record shortages in Rescue Requirements (/rescue/requirements) linked to the incident.",
                "Raise a Help Request to Food & Resources or Administration for external supplies.",
                "Review shared resources in /rescue/shared-operations for available stock across departments.",
            ],
            [],
            ["Do not use equipment recorded as unavailable without confirmation.", "Do not invent stock figures."],
            ["How do I dispatch a rescue team?", "What actions should the rescue team take?", "Which rescue teams are available?"],
        ),
        "verification": _resp(
            "Verifying incidents on the ground (Rescue)",
            "Confirm the situation with field evidence and update the incident so other departments share one accurate picture.",
            [
                "Open the incident and review the original report, location and any duplicates.",
                "Reach the location safely or review a team's Field Update with time, location and observations.",
                "Record what is confirmed (people trapped, buildings damaged, access blocked) in Field Updates (/rescue/field-updates).",
                "Flag hazards and access constraints in the update so other teams can plan.",
                "Update the incident status when verified; note what remains unverified.",
            ],
            [],
            ["Do not mark a location clear without visiting or confirming with a reliable field report.", "Do not share victim personal data."],
            ["How do I dispatch a rescue team?", "What actions should the rescue team take?", "Which rescue teams are available?"],
        ),
        "status": _resp(
            "Current rescue situation (Rescue)",
            "Review your assigned incidents, SOS queue and team availability; the snapshot below is read from AEGIS at the time of your question.",
            [
                "Rescue Dashboard (/rescue) for active and critical counts.",
                "Assigned Incidents (/rescue/incidents) and SOS Requests (/rescue/sos) for the live queue.",
                "Team Availability (/rescue/availability) and Team Assignments (/rescue/assignments) for capacity.",
                "Rescue AI Briefing (/rescue/ai) for the priority queue and suggested matches.",
            ],
            [],
            ["Do not rely on stale figures copied into chat."],
            ["How do I dispatch a rescue team?", "What actions should the rescue team take?", "Which rescue teams are available?"],
        ),
        "satellite": _resp(
            "Satellite monitoring for rescue planning (Rescue)",
            "Satellite before/after imagery and computed severity indicate where impact is concentrated; they cannot locate individual trapped people.",
            [
                "Ask Administration for the satellite job on your area, or open the completed job details shared by them.",
                "Use the Before/After preview and change map to understand flood extent or burn disturbance around the incident.",
                "Use the computed severity only as a prioritisation indicator, not as a confirmation of on-ground conditions.",
                "Confirm locations and access with field teams before committing a rescue route.",
            ],
            [],
            ["Do not use satellite imagery to claim a person has been found.", "Do not treat preliminary severity as official damage assessment."],
            ["What actions should the rescue team take?", "How do I dispatch a rescue team?", "Which rescue teams are available?"],
        ),
        "navigation": _resp(
            "Rescue modules",
            "Routes available to Rescue staff.",
            [],
            [{"heading": "Module map", "items": None}],
            [],
            ["What actions should the rescue team take in this emergency?", "How do I dispatch a rescue team?", "Which rescue teams are available?"],
        ),
        "default": _resp(
            "AEGIS Rescue Assistant",
            "I explain rescue workflows — dispatch, team availability, field updates and inter-department support. I never dispatch a team or invent incident data.",
            [
                "Ask about assigning a team, recording field updates, requesting medical or security support, or checking availability.",
                "I can outline the exact Rescue page and the checks needed before a dispatch is confirmed.",
            ],
            [],
            ["Do not treat assistant text as a dispatch order."],
            ["What actions should the rescue team take in this emergency?", "How do I dispatch a rescue team?", "How do I request medical support?"],
        ),
    },
    "medical": {
        "label": "Medical",
        "scope": "triage, hospital capacity, ambulances, transfers and medical resources",
        "modules": [
            "Medical Dashboard: /medical",
            "Medical AI Overview: /medical/ai · Situation Report: /medical/situation-report",
            "Emergency Medical Requests: /medical/requests · Medical Assignments: /medical/assignments",
            "Operations Map: /medical/map",
            "Hospital Management: /medical/hospitals · Hospital Availability: /medical/hospital-availability",
            "Ambulances: /medical/ambulances · Patient Transfers: /medical/transfers",
            "Medical Resources: /medical/resources · Blood Bank: /medical/blood-banks",
            "Teams: /medical/teams · Personnel: /medical/personnel · Organizations: /medical/organizations",
            "Interdepartmental Coordination: /medical/shared-operations",
            "Field Updates: /medical/field-updates · Analytics: /medical/analytics · Notifications: /medical/notifications",
            "My Profile: /medical/profile · Settings: /medical/settings",
        ],
        "prompts": [
            "What actions should the medical team take in this emergency?",
            "How do I check hospital bed availability?",
            "How do I arrange an ambulance or patient transfer?",
            "What is the triage priority for the injured?",
        ],
        "emergency": _resp(
            "Medical team — emergency response actions",
            "Medical leads triage and patient care. Confirm casualties and severity, match them to current hospital and ambulance capacity, and record every handover.",
            [
                "Open Medical AI Overview (/medical/ai) and Emergency Medical Requests (/medical/requests) to see current medical demand and priority.",
                "Triage reported casualties by severity (critical bleeding/airway first) using the situation report and request details.",
                "Check Hospital Availability (/medical/hospital-availability) for beds, ICU and specialty capacity before routing patients.",
                "Assign an available ambulance (/medical/ambulances) or request Rescue support for extraction from the scene.",
                "Create a patient transfer (/medical/transfers) when a hospital cannot provide the required level of care.",
                "Check blood bank and medical resources (/medical/blood-banks, /medical/resources) and request replenishment via Help Requests.",
                "Record Field Updates (/medical/field-updates) with time, triage category and handover destination; update request status in Medical AI review.",
            ],
            [
                {"heading": "Coordination needs", "items": [
                    "Rescue — extraction of trapped or immobile casualties.",
                    "Security — access, route clearance and crowd control for ambulances.",
                    "Food & Resources — water, food and shelter for patients' families and medical camps.",
                    "Administration — escalation for multi-hospital or mass-casualty events.",
                ]},
                {"heading": "Privacy", "items": [
                    "Do not share patient names, phone numbers or medical details in shared department channels.",
                    "Use request reference IDs for coordination.",
                ]},
            ],
            [
                "Do not promise transport or a bed that is not confirmed in current availability records.",
                "Do not share patient-identifying information outside authorised records.",
                "Do not delay Emergency Medical Review for a critical casualty.",
            ],
            ["How do I check hospital bed availability?", "How do I arrange an ambulance?", "What is the triage priority?"],
        ),
        "dispatch": _resp(
            "Assigning ambulances and medical teams",
            "Match the request to current ambulance, team and hospital capacity, then record the assignment and handover.",
            [
                "Open Emergency Medical Requests (/medical/requests) and review severity and location.",
                "Check Ambulances (/medical/ambulances) for an available unit and Hospital Availability (/medical/hospital-availability) for receiving capacity.",
                "Create the assignment in Medical Assignments (/medical/assignments) or update the ambulance status.",
                "Record the patient transfer in /medical/transfers if movement between facilities is required.",
                "Update Field Updates and the request review status with time and outcome.",
            ],
            [],
            ["Do not dispatch an ambulance recorded as unavailable.", "Do not bypass triage priority for non-critical transport."],
            ["What actions should the medical team take in this emergency?", "How do I check hospital bed availability?", "What is the triage priority?"],
        ),
        "coordination": _resp(
            "Medical coordination with other departments",
            "Use Help Requests and department channels to get extraction, access and supplies while keeping patient details private.",
            [
                "Open Interdepartmental Coordination (/medical/shared-operations).",
                "Help Requests tab: request Rescue for extraction, Security for ambulance access, Food & Resources for medical camp supplies.",
                "Department Chat tab: use the Medical Support channel and refer to cases by request/incident reference only.",
                "Joint Operations tab: join multi-department operations such as mass-casualty events.",
                "Record all coordination in Field Updates and Notifications.",
            ],
            [],
            ["Do not post patient-identifying details in shared channels."],
            ["What actions should the medical team take?", "How do I check hospital bed availability?", "How do I arrange a patient transfer?"],
        ),
        "resources": _resp(
            "Medical resources, beds and blood bank",
            "Report capacity from live records so triage decisions use current figures.",
            [
                "Open Hospital Availability (/medical/hospital-availability) to record and view bed and capability status.",
                "Open Medical Resources (/medical/resources) and Blood Bank (/medical/blood-banks) for supplies and blood groups.",
                "Update availability after every admission, discharge or transfer.",
                "Request shortages through Help Requests or notify Administration for inter-facility movement.",
            ],
            [],
            ["Do not report a bed or blood unit as available without confirming the record.", "Do not guess stock quantities."],
            ["How do I check hospital bed availability?", "How do I arrange a patient transfer?", "What actions should the medical team take?"],
        ),
        "verification": _resp(
            "Reviewing medical requests and reports",
            "Verify the request against live data and review AI suggestions before acting; AI recommendations never replace clinical judgment.",
            [
                "Open Medical AI Overview (/medical/ai) and Emergency Medical Requests (/medical/requests).",
                "Read the original request, location and reported condition; cross-check with Field Updates and the situation report.",
                "Use the Medical AI review endpoint through the request detail to record your clinical decision.",
                "Update request status and add a Field Update with verified facts.",
                "Flag any duplicate or incomplete request to Rescue/Administration.",
            ],
            [],
            ["Do not accept an AI suggestion without officer review.", "Do not disclose patient details."],
            ["What actions should the medical team take?", "How do I arrange an ambulance?", "How do I check hospital bed availability?"],
        ),
        "status": _resp(
            "Current medical situation",
            "Check the Medical AI Overview, requests and hospital availability for live figures; the snapshot below is read from AEGIS when you ask.",
            [
                "Medical Dashboard (/medical) and Medical AI Overview (/medical/ai).",
                "Emergency Medical Requests (/medical/requests) and Medical Assignments (/medical/assignments).",
                "Hospital Availability (/medical/hospital-availability), Ambulances (/medical/ambulances) and Transfers (/medical/transfers).",
                "Situation Report (/medical/situation-report) for a consolidated view.",
            ],
            [],
            ["Do not rely on stale figures copied into chat."],
            ["What actions should the medical team take in this emergency?", "How do I check hospital bed availability?", "What is the triage priority?"],
        ),
        "satellite": _resp(
            "Satellite monitoring for medical planning (Medical)",
            "Satellite before/after imagery and severity help estimate where casualties may cluster and plan hospital/ambulance staging; they do not identify individuals.",
            [
                "Use the Before/After previews and computed severity from an Administration satellite job for the affected area.",
                "Map hospitals, ambulances and staging areas against the affected zone on the Operations Map.",
                "Confirm actual casualty numbers through Emergency Medical Requests and Field Updates.",
            ],
            [],
            ["Do not treat preliminary severity as a casualty count.", "Do not use imagery to locate individual people."],
            ["What actions should the medical team take?", "How do I check hospital bed availability?", "What is the triage priority?"],
        ),
        "navigation": _resp(
            "Medical modules",
            "Routes available to Medical staff.",
            [],
            [{"heading": "Module map", "items": None}],
            [],
            ["What actions should the medical team take in this emergency?", "How do I check hospital bed availability?", "How do I arrange an ambulance?"],
        ),
        "default": _resp(
            "AEGIS Medical Assistant",
            "I explain medical response workflows — triage, hospital availability, ambulances, transfers and resources. I never make a clinical decision or invent capacity figures.",
            [
                "Ask about triage priorities, bed availability, ambulance or transfer steps, blood-bank needs or coordinating with Rescue/Security.",
                "I will point to the exact Medical page and the checks needed before an action is recorded.",
            ],
            [],
            ["Do not treat assistant text as a clinical instruction."],
            ["What actions should the medical team take in this emergency?", "How do I check hospital bed availability?", "What is the triage priority?"],
        ),
    },
    "food-resources": {
        "label": "Food & Resources",
        "scope": "food, water, shelter, relief stock, allocation and distribution",
        "modules": [
            "Resources Dashboard: /food-resources",
            "Food & Resources AI: /food-resources/ai",
            "Resource Requests: /food-resources/requests · Inventory: /food-resources/inventory",
            "Resource Allocations: /food-resources/allocations · Distributions: /food-resources/distributions · Deliveries: /food-resources/deliveries",
            "Operations Map: /food-resources/map",
            "Suppliers: /food-resources/suppliers · Warehouses: /food-resources/warehouses",
            "Distribution Centres: /food-resources/distribution-centres · Community Kitchens: /food-resources/kitchens",
            "Shortage Monitoring: /food-resources/shortages",
            "Teams: /food-resources/teams · Personnel: /food-resources/personnel · Organizations: /food-resources/organizations",
            "Interdepartmental Coordination: /food-resources/shared-operations",
            "Field Updates: /food-resources/field-updates · Analytics: /food-resources/analytics · Notifications: /food-resources/notifications",
            "My Profile: /food-resources/profile · Settings: /food-resources/settings",
        ],
        "prompts": [
            "What actions should Food & Resources take in this emergency?",
            "Where are the current shortages?",
            "How do I allocate food and water to a relief centre?",
            "Which deliveries are delayed?",
        ],
        "emergency": _resp(
            "Food & Resources — emergency response actions",
            "Confirm demand, verify available stock, then allocate and deliver through the proper records. Every quantity must come from a current authorised record.",
            [
                "Open Resource Requests (/food-resources/requests) and Shortage Monitoring (/food-resources/shortages) to see what is needed and where.",
                "Check Inventory (/food-resources/inventory), Warehouses (/food-resources/warehouses) and Distribution Centres (/food-resources/distribution-centres) for available stock and capacity.",
                "Ask Food & Resources AI (/food-resources/ai) for demand by category and location, shortages and suggested priorities (suggestions require officer approval).",
                "Create the allocation in Resource Allocations (/food-resources/allocations) from the nearest stocked source and record the approval.",
                "Plan delivery through Deliveries (/food-resources/deliveries) and Distribution (/food-resources/distributions) including vehicles and distribution points.",
                "Request Rescue/transport or Security escort via Help Requests (/food-resources/shared-operations) if routes are blocked or unsafe.",
                "Record Field Updates (/food-resources/field-updates) with what was delivered, where and to whom, and update request status.",
            ],
            [
                {"heading": "Priority order", "items": [
                    "Drinking water and medical/ORS supplies for critical locations first.",
                    "Food, shelter and blankets for evacuated families and relief centres next.",
                    "Coordinate with Medical for medical-camp supplies and with Security for safe distribution points.",
                ]},
                {"heading": "Distinguish water rescue from drinking water", "items": [
                    "Requests about trapped or stranded people are a Rescue task, not a food allocation.",
                ]},
            ],
            [
                "Do not allocate stock that is not confirmed available and unexpired.",
                "Do not commit deliveries without confirming a vehicle/driver or route.",
                "Do not share beneficiary personal details outside authorised records.",
            ],
            ["Where are the current shortages?", "How do I allocate food and water?", "Which deliveries are delayed?"],
        ),
        "dispatch": _resp(
            "Allocating stock and dispatching deliveries",
            "Allocation is officer-approved; delivery tracking follows the allocation from warehouse or centre to the request location.",
            [
                "Open Resource Requests (/food-resources/requests) and confirm the requested category, quantity and location.",
                "Check available stock in Inventory (/food-resources/inventory) and choose the nearest distribution centre or warehouse.",
                "Create the allocation in Resource Allocations (/food-resources/allocations) with quantity and approval.",
                "Create the delivery in Deliveries (/food-resources/deliveries) with vehicle and responsible team, then update status as it moves.",
                "Record the distribution in Distributions (/food-resources/distributions) and update request status.",
            ],
            [],
            ["Do not allocate unverified or expired stock.", "Do not mark delivered without a field confirmation."],
            ["What actions should Food & Resources take?", "Where are the current shortages?", "Which deliveries are delayed?"],
        ),
        "coordination": _resp(
            "Coordinating food & relief with other departments",
            "Use Help Requests and department channels to get transport, security and medical coordination.",
            [
                "Open Interdepartmental Coordination (/food-resources/shared-operations).",
                "Help Requests tab: request Rescue for transport through flooded routes, Security for safe distribution, Medical for medical camp supplies.",
                "Department Chat tab: use Resource Coordination or Incident Operations channel.",
                "Joint Operations tab: join operations involving multiple departments.",
                "Shared Resources tab: check available centrally recorded stock and transport.",
            ],
            [],
            ["Do not rely on untracked chat requests for urgent supplies."],
            ["What actions should Food & Resources take?", "Where are the current shortages?", "How do I allocate food and water?"],
        ),
        "resources": _resp(
            "Stock, shortages and relief resources",
            "Use live inventory, shortage and demand records — never guessed quantities.",
            [
                "Open Inventory (/food-resources/inventory) for reported, verified and stale stock.",
                "Open Shortage Monitoring (/food-resources/shortages) for gaps by category and location.",
                "Open Food & Resources AI (/food-resources/ai) for demand by category/location and suggested distribution priorities.",
                "Check Warehouses, Distribution Centres and Community Kitchens for capacity.",
                "Raise replenishment through Resource Requests or Help Requests to Administration.",
            ],
            [],
            ["Do not count expired or unverified stock as available.", "Do not report a quantity without checking the record."],
            ["How do I allocate food and water?", "Which deliveries are delayed?", "What actions should Food & Resources take?"],
        ),
        "verification": _resp(
            "Verifying stock and demand records",
            "Confirm reported figures against verified records and field updates before allocating.",
            [
                "Open Inventory and check the status of the stock record (reported, verified, stale, expired).",
                "Confirm demand from Resource Requests and Field Updates rather than unverified messages.",
                "Ask the reporting team to update the record if it is stale.",
                "Record the verification outcome through Field Updates or the record update.",
            ],
            [],
            ["Do not allocate based on an unverified stock count.", "Do not treat an unverified beneficiary report as confirmed demand."],
            ["What actions should Food & Resources take?", "Where are the current shortages?", "How do I allocate food and water?"],
        ),
        "status": _resp(
            "Current food & resources situation",
            "Check the Resources Dashboard, shortages and deliveries for live figures; the snapshot below is read from AEGIS when you ask.",
            [
                "Resources Dashboard (/food-resources) and Food & Resources AI (/food-resources/ai).",
                "Resource Requests (/food-resources/requests), Shortage Monitoring (/food-resources/shortages) and Inventory (/food-resources/inventory).",
                "Allocations (/food-resources/allocations), Distributions (/food-resources/distributions) and Deliveries (/food-resources/deliveries).",
            ],
            [],
            ["Do not rely on stale figures copied into chat."],
            ["What actions should Food & Resources take in this emergency?", "Where are the current shortages?", "Which deliveries are delayed?"],
        ),
        "satellite": _resp(
            "Satellite monitoring for relief planning (Food & Resources)",
            "Satellite before/after imagery and severity help estimate which areas may need relief and which routes may be affected; they are preliminary indicators.",
            [
                "Ask Administration for the satellite job covering the affected area.",
                "Use the Before/After preview and severity to prioritise locations for stock pre-positioning.",
                "Match the affected area to Resource Requests and Shortage Monitoring records.",
                "Confirm actual needs with field teams before committing stock.",
            ],
            [],
            ["Do not treat satellite severity as a confirmed beneficiary count.", "Do not rely on satellite alone for road access."],
            ["What actions should Food & Resources take?", "Where are the current shortages?", "How do I allocate food and water?"],
        ),
        "navigation": _resp(
            "Food & Resources modules",
            "Routes available to Food & Resources staff.",
            [],
            [{"heading": "Module map", "items": None}],
            [],
            ["What actions should Food & Resources take in this emergency?", "Where are the current shortages?", "How do I allocate food and water?"],
        ),
        "default": _resp(
            "AEGIS Food & Resources Assistant",
            "I explain relief supply workflows — demand, inventory, shortages, allocation, distribution and deliveries. I never invent stock figures or allocate resources.",
            [
                "Ask about shortages, stock status, allocation steps, delivery tracking or requesting transport support.",
                "I will point to the exact Food & Resources page and the checks needed before an allocation is recorded.",
            ],
            [],
            ["Do not treat assistant text as an approved allocation."],
            ["What actions should Food & Resources take in this emergency?", "Where are the current shortages?", "How do I allocate food and water?"],
        ),
    },
    "security": {
        "label": "Security",
        "scope": "perimeter, access control, crowd safety, evacuation routes and restricted areas",
        "modules": [
            "Security Dashboard: /security",
            "Security AI Briefing: /security/ai",
            "Assignments: /security/assignments · Requests: /security/requests · Active Incidents: /security/incidents",
            "Operations Map: /security/map",
            "Teams: /security/teams · Team Availability: /security/team-availability · Personnel: /security/personnel",
            "Organizations: /security/organizations",
            "Evacuation Management: /security/evacuation · Crowd Management: /security/crowd",
            "Restricted Area Management: /security/restricted-areas · Access Coordination: /security/access-coordination",
            "Interdepartmental Coordination: /security/shared-operations",
            "Field Updates: /security/field-updates · Analytics: /security/analytics · Notifications: /security/notifications",
            "My Profile: /security/profile · Settings: /security/settings",
        ],
        "prompts": [
            "What actions should the security team take in this emergency?",
            "How do I set up a perimeter and restricted area?",
            "How do I coordinate evacuation routes and crowd control?",
            "How do I grant access to rescue and medical teams?",
        ],
        "emergency": _resp(
            "Security team — emergency response actions",
            "Security protects people and keeps routes open for responders. Secure the area, manage crowds and coordinate access for Rescue, Medical and Food & Resources.",
            [
                "Open Active Security Incidents (/security/incidents), Security Requests (/security/requests) and Assignments (/security/assignments) to see the threat and task queue.",
                "Open the Operations Map (/security/map) and check the area for evacuation routes, crowd density and access points.",
                "Establish a perimeter and mark restricted areas (/security/restricted-areas) so unauthorized people stay out and emergency routes stay clear.",
                "Deploy available teams (/security/team-availability) to crowd management (/security/crowd), traffic control and access coordination.",
                "Coordinate access passes for Rescue, Medical and relief vehicles through Access Coordination (/security/access-coordination).",
                "Record Field Updates (/security/field-updates) with time, location and access status; update assignment status.",
                "Escalate to Administration or call 112/police support for violence or large crowd emergencies; coordinate through Interdepartmental Coordination.",
            ],
            [
                {"heading": "Supporting other departments", "items": [
                    "Rescue — clear approach routes, secure extraction sites and keep bystanders back.",
                    "Medical — secure ambulance access and triage area perimeter.",
                    "Food & Resources — safe, orderly distribution points and crowd queues.",
                ]},
                {"heading": "Use Security AI", "items": [
                    "Open Security AI Briefing (/security/ai) for reported blockages, evacuation concerns, conflicts and delayed items (labelled by source).",
                ]},
            ],
            [
                "Do not use force beyond lawful authority; escalate to police for criminal or violent threats.",
                "Do not block emergency access routes for Rescue or Medical.",
                "Do not share victim personal details in shared channels.",
            ],
            ["How do I set up a perimeter and restricted area?", "How do I coordinate evacuation routes?", "How do I grant access to rescue teams?"],
        ),
        "dispatch": _resp(
            "Deploying security teams and access control",
            "Match available teams to access, crowd and perimeter tasks and record the assignment.",
            [
                "Open Assignments (/security/assignments) and the Operations Map (/security/map).",
                "Check Team Availability (/security/team-availability) and Personnel (/security/personnel).",
                "Assign teams to crowd management, restricted areas or access coordination with clear instructions and location.",
                "Record access requests in Access Coordination (/security/access-coordination) for other departments.",
                "Update status in Field Updates as posts are established or cleared.",
            ],
            [],
            ["Do not assign a team already marked unavailable.", "Do not leave an emergency access route unguarded."],
            ["What actions should the security team take?", "How do I set up a restricted area?", "How do I coordinate evacuation routes?"],
        ),
        "coordination": _resp(
            "Coordinating security with other departments",
            "Use Help Requests, Department Chat and Joint Operations to coordinate access and protection with Rescue, Medical and Food & Resources.",
            [
                "Open Interdepartmental Coordination (/security/shared-operations).",
                "Help Requests tab: accept or raise requests for route clearance, convoy escort or distribution security.",
                "Department Chat tab: use Incident Operations or Field Updates channels.",
                "Joint Operations tab: join operations involving evacuation or mass-casualty response.",
                "Record all access decisions in Access Coordination and Field Updates.",
            ],
            [],
            ["Do not use chat for urgent dispatch instead of tracked assignments."],
            ["What actions should the security team take?", "How do I grant access to rescue teams?", "How do I set up a perimeter?"],
        ),
        "resources": _resp(
            "Security resources and teams",
            "Track teams, availability and equipment in live records before committing them.",
            [
                "Open Team Availability (/security/team-availability), Teams (/security/teams) and Personnel (/security/personnel).",
                "Check Security Requests (/security/requests) for equipment or support needs.",
                "Review Organizations (/security/organizations) for partner agencies.",
                "Raise shortages through Help Requests to Administration.",
            ],
            [],
            ["Do not report a team as available without checking the record.", "Do not invent equipment quantities."],
            ["What actions should the security team take?", "How do I set up a perimeter?", "How do I coordinate evacuation routes?"],
        ),
        "verification": _resp(
            "Verifying security reports and alerts",
            "Check the source, time and location of a security alert and distinguish victim-reported from confirmed information.",
            [
                "Open the incident in Active Security Incidents and review the reported source and verification state.",
                "Cross-check with Field Updates, assigned team observations and official alerts; flag conflicting or outdated alerts.",
                "Use Security AI Briefing (/security/ai) to see conflicts, delayed items and field verification requirements (labelled by source).",
                "Record the verified position in Field Updates and update assignment status.",
            ],
            [],
            ["Do not treat an unverified report as confirmed fact.", "Do not share unverified warnings publicly."],
            ["What actions should the security team take?", "How do I set up a perimeter?", "How do I coordinate evacuation routes?"],
        ),
        "status": _resp(
            "Current security situation",
            "Check the Security Dashboard, incidents and assignments for live figures; the snapshot below is read from AEGIS when you ask.",
            [
                "Security Dashboard (/security) and Security AI Briefing (/security/ai).",
                "Active Security Incidents (/security/incidents), Requests (/security/requests) and Assignments (/security/assignments).",
                "Operations Map (/security/map) for access and evacuation routes.",
            ],
            [],
            ["Do not rely on stale figures copied into chat."],
            ["What actions should the security team take in this emergency?", "How do I set up a perimeter?", "How do I coordinate evacuation routes?"],
        ),
        "satellite": _resp(
            "Satellite monitoring for security planning (Security)",
            "Satellite before/after imagery and severity indicate affected areas to help plan perimeter, evacuation routes and crowd management; they cannot track individuals.",
            [
                "Use the Before/After previews and computed severity from an Administration satellite job for the affected area.",
                "Overlay evacuation routes and restricted areas on the Operations Map relative to the affected zone.",
                "Confirm ground conditions and crowd density with field teams.",
            ],
            [],
            ["Do not use satellite imagery to identify or track individual people.", "Do not treat preliminary severity as confirmed damage."],
            ["What actions should the security team take?", "How do I set up a perimeter?", "How do I coordinate evacuation routes?"],
        ),
        "navigation": _resp(
            "Security modules",
            "Routes available to Security staff.",
            [],
            [{"heading": "Module map", "items": None}],
            [],
            ["What actions should the security team take in this emergency?", "How do I set up a perimeter?", "How do I coordinate evacuation routes?"],
        ),
        "default": _resp(
            "AEGIS Security Assistant",
            "I explain security workflows — perimeter, restricted areas, crowd control, evacuation routes, access coordination and inter-department support. I never deploy teams or invent incident data.",
            [
                "Ask about setting up a perimeter, managing crowds, coordinating evacuation or granting access to other departments.",
                "I will point to the exact Security page and the checks needed before an action is recorded.",
            ],
            [],
            ["Do not treat assistant text as a deployment order."],
            ["What actions should the security team take in this emergency?", "How do I set up a perimeter?", "How do I coordinate evacuation routes?"],
        ),
    },
}


# ---------------------------------------------------------------------------
# Live snapshot (staff roles)
# ---------------------------------------------------------------------------
def _live_snapshot(role: str, user_id: Optional[str]) -> Optional[List[str]]:
    """Read a small, safe operational snapshot from AEGIS PostgreSQL.

    Returns a list of items for the "Current operational snapshot" section, or
    None when the database is unavailable. Never raises.
    """
    if role == "citizen":
        return None
    try:
        from .db import get_connection

        with get_connection() as conn:
            row = conn.execute(
                """SELECT
                    COUNT(*) FILTER (WHERE status NOT IN ('resolved','Resolved','Closed','closed')) AS active,
                    COUNT(*) FILTER (WHERE LOWER(COALESCE(severity,'')) = 'critical' AND status NOT IN ('resolved','Resolved','Closed','closed')) AS critical,
                    COUNT(*) FILTER (WHERE status NOT IN ('resolved','Resolved','Closed','closed') AND created_at > NOW() - INTERVAL '24 hours') AS recent
                   FROM incidents"""
            ).fetchone() or {}
            sos = conn.execute(
                "SELECT COUNT(*) AS open_sos FROM sos_requests WHERE status NOT IN ('Resolved','Closed','resolved','closed')"
            ).fetchone() or {}
            items = [
                f"Active incidents: {int(row.get('active') or 0)} (critical: {int(row.get('critical') or 0)}; new in last 24 h: {int(row.get('recent') or 0)}).",
                f"Open SOS requests: {int(sos.get('open_sos') or 0)}.",
            ]
            if role in ("admin", "administration"):
                approvals = conn.execute(
                    "SELECT COUNT(*) AS pending FROM verification_requests WHERE status = 'Pending'"
                ).fetchone() or {}
                items.append(f"Pending account approvals: {int(approvals.get('pending') or 0)}.")
            return items
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------
class AssistantEngine:
    """Deterministic role-aware assistant with optional Groq polish."""

    def __init__(self, principal: Any = None, role: Optional[str] = None):
        self.principal = principal
        self.role = role or resolve_role(principal)
        self.role_label = ROLE_LABELS.get(self.role, "Citizen")

    # -- public API ---------------------------------------------------------
    def respond(
        self,
        question: str,
        language: str = "en",
        context: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
        include_live: bool = True,
    ) -> Dict[str, Any]:
        question = (question or "").strip()
        intent, hazard = detect_intent(question)
        structured = self._structured(intent, hazard, question)
        # Fill navigation module list for staff roles.
        if self.role in STAFF_ROLES and intent == "navigation":
            modules = list(STAFF_ROLES[self.role]["modules"])
            structured["sections"] = [{"heading": "Module map", "items": modules}]
        # Add live operational snapshot for staff roles on operational questions.
        live_items = None
        if include_live and self.role != "citizen" and intent in ("emergency_actions", "status", "dispatch", "verification", "resources", "coordination", "general"):
            live_items = _live_snapshot(self.role, getattr(self.principal, "user_id", None))
            if live_items:
                structured["sections"].append({
                    "heading": "Current operational snapshot (live from AEGIS)",
                    "items": live_items,
                })

        answer = _render(structured)
        if self.role == "citizen" and "112" not in answer:
            answer += "\n\nFor immediate danger, call 112 and use AEGIS SOS."
        if self.role != "citizen":
            answer += "\n\nAI decision support only. Confirm actions in the authorised AEGIS module; nothing is dispatched, approved or allocated until recorded by an officer."

        prompts = self._prompts(intent)
        if structured.get("next_questions"):
            prompts = structured["next_questions"][:4]
        return {
            "answer": answer,
            "structured": structured,
            "intent": intent,
            "hazard": hazard,
            "role": self.role,
            "role_label": self.role_label,
            "department": self.role if self.role in DEPARTMENT_ROLES else None,
            "suggested_prompts": prompts[:4],
            "disclaimer": (
                "General safety guidance for citizens; in immediate danger call 112 and use SOS."
                if self.role == "citizen"
                else "AI decision support only; an authorised officer must confirm every operational action in AEGIS."
            ),
        }

    # -- internals ----------------------------------------------------------
    def _structured(self, intent: str, hazard: Optional[str], question: str) -> Dict[str, Any]:
        if self.role == "citizen":
            return _citizen_response(intent, hazard, question)
        cfg = STAFF_ROLES[self.role]
        key = intent
        if key == "emergency_actions":
            key = "emergency"
        if key in ("reporting", "sos", "family"):
            key = "emergency"
        if key == "relief":
            key = "resources"
        if key == "help":
            return _resp(
                f"AEGIS {cfg['label']} Assistant",
                f"I support {cfg['scope']} in AEGIS. Answers are grounded in AEGIS workflows and the live snapshot when available.",
                cfg["prompts"],
                [{"heading": "What I can explain", "items": [
                    "Role-specific emergency actions and dispatch steps.",
                    "Coordination with other departments through Help Requests, Department Chat and Joint Operations.",
                    "Resources, verification and incident status checks.",
                    "Exact AEGIS pages and the checks required before an action is confirmed.",
                ]}],
                [],
                cfg["prompts"],
            )
        response = cfg.get(key) or cfg["default"]
        # copy so we never mutate module-level dicts
        return {
            "title": response["title"],
            "summary": response["summary"],
            "steps": list(response.get("steps") or []),
            "sections": [dict(sec) for sec in (response.get("sections") or [])],
            "do_not": list(response.get("do_not") or []),
            "next_questions": list(response.get("next_questions") or []),
        }

    def _prompts(self, intent: str) -> List[str]:
        if self.role == "citizen":
            return list((CITIZEN_GENERIC_EMERGENCY.get("next_questions") or [])[:4])
        return list(STAFF_ROLES[self.role]["prompts"])

    # -- greeting for proactive staff assistant ----------------------------
    def greeting(self) -> Dict[str, Any]:
        if self.role == "citizen":
            return {
                "role": "citizen",
                "role_label": "Citizen",
                "title": "AEGIS Citizen Assistant",
                "message": "Tell me what is happening and I will give clear, ordered safety steps. In immediate danger, call 112 and use SOS.",
                "suggested_prompts": [
                    "What should I do in a flood right now?",
                    "How do I send an SOS?",
                    "What happens after I submit a report?",
                    "Where can I get relief or shelter?",
                ],
            }
        cfg = STAFF_ROLES[self.role]
        return {
            "role": self.role,
            "role_label": self.role_label,
            "title": f"AEGIS {cfg['label']} Assistant",
            "message": f"I support {cfg['scope']}. Ask about emergency actions, dispatch, coordination, resources or verification; I answer from the live AEGIS snapshot when available.",
            "suggested_prompts": list(cfg["prompts"][:4]),
        }


# ---------------------------------------------------------------------------
# Optional Groq polish
# ---------------------------------------------------------------------------
def polish_with_groq(
    draft: Dict[str, Any], question: str, language: str = "en",
    history: Optional[List[Dict[str, str]]] = None, context: Optional[str] = None,
) -> Optional[str]:
    """Optionally rewrite the draft answer with Groq, preserving its structure."""
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    language_names = {"en": "English", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "gu": "Gujarati",
                      "pa": "Punjabi", "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam",
                      "or": "Odia", "as": "Assamese", "ur": "Urdu"}
    response_language = language_names.get(language, "the same language as the user's question")
    system = (
        "You are the role-aware AEGIS assistant for an Indian disaster-response platform. "
        f"Respond to a {draft.get('role_label')} user. Match the user's selected language: {response_language}. "
        "You MUST keep the draft's role-specific actions, numbered order, headings and safety warnings; do not "
        "invent live data, resource quantities, dispatch, approvals or assignments. Do not change the meaning, "
        "add features that do not exist, or soften safety instructions. Return the improved answer only, with a "
        "short title, a summary, numbered steps and bullet points under headings. Never claim an action has "
        "occurred unless the backend confirms it. For immediate danger include calling 112 and AEGIS SOS.\n\n"
        f"DRAFT ANSWER (role={draft.get('role')}):\n{draft.get('answer')}"
    )
    messages: List[Dict[str, str]] = [{"role": "system", "content": system}]
    for item in (history or [])[-10:]:
        role = item.get("role")
        content = item.get("content") or item.get("message") or ""
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": str(content)[:4000]})
    if context:
        messages.append({"role": "system", "content": f"Current page and authenticated user context (not permission to disclose other records): {context}"})
    messages.append({"role": "user", "content": question})
    try:
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps({"model": model, "messages": messages, "temperature": 0.2, "max_tokens": 1100}).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as response:
            payload = json.loads(response.read().decode())
            return (payload["choices"][0]["message"]["content"] or "").strip() or None
    except Exception:
        return None
