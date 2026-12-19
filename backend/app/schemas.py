from typing import Optional
from pydantic import BaseModel, Field

class IncidentCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=180)
    description: str = Field(min_length=5, max_length=5000)
    category: Optional[str] = Field(default=None, max_length=80)
    hazard_type: Optional[str] = Field(default=None, max_length=80)
    severity: str = "Medium"
    latitude: float
    longitude: float
    reporter_id: Optional[str] = None
    address: Optional[str] = None

class SOSCreate(BaseModel):
    latitude: float
    longitude: float
    description: Optional[str] = "Emergency assistance requested"
    emergency_type: Optional[str] = "General"
    reporter_id: Optional[str] = None

class FamilyAssistanceCreate(BaseModel):
    requester_id: Optional[str] = None
    full_name: Optional[str] = None
    contact: Optional[str] = None
    person_name: str = Field(min_length=2, max_length=160)
    last_seen: str = Field(min_length=2, max_length=500)
    description: Optional[str] = Field(default="", max_length=3000)
