from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class _B(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Lat = Field(default=None, ge=-90, le=90)
Lon = Field(default=None, ge=-180, le=180)


class HospitalIn(_B):
    name: str = Field(min_length=1, max_length=200)
    hospital_type: Literal["Government", "Private", "Other"] = "Other"
    district: Optional[str] = Field(default=None, max_length=100)
    address: Optional[str] = Field(default=None, max_length=300)
    latitude: Optional[float] = Lat
    longitude: Optional[float] = Lon
    contact_phone: Optional[str] = Field(default=None, max_length=40)
    coordinator_name: Optional[str] = Field(default=None, max_length=100)
    services: List[str] = Field(default_factory=list, max_length=30)
    total_beds: Optional[int] = Field(default=None, ge=0)
    icu_beds: Optional[int] = Field(default=None, ge=0)


class AvailabilityIn(_B):
    status: Literal["Available", "Limited", "Full", "Unavailable"]
    beds_available: Optional[int] = Field(default=None, ge=0)
    icu_available: Optional[int] = Field(default=None, ge=0)
    ventilators_available: Optional[int] = Field(default=None, ge=0)
    oxygen_available: Optional[bool] = None
    services_available: List[str] = Field(default_factory=list, max_length=30)
    verified: bool = False
    note: Optional[str] = Field(default=None, max_length=500)


class AmbulanceIn(_B):
    callsign: str = Field(min_length=1, max_length=60)
    vehicle_type: Literal["BLS", "ALS", "Neonatal", "Patient Transport", "Mobile Medical Unit", "Other"] = "Other"
    base_hospital_id: Optional[str] = None
    capabilities: List[str] = Field(default_factory=list, max_length=20)
    status: Literal["Available", "Assigned", "On Duty", "Returning", "Under Maintenance", "Unavailable"] = "Unavailable"
    latitude: Optional[float] = Lat
    longitude: Optional[float] = Lon


class AmbulanceStatusIn(_B):
    status: Literal["Available", "Assigned", "On Duty", "Returning", "Under Maintenance", "Unavailable"]
    latitude: Optional[float] = Lat
    longitude: Optional[float] = Lon
    assigned_request_ref: Optional[str] = Field(default=None, max_length=60)


class ResourceIn(_B):
    name: str = Field(min_length=1, max_length=150)
    category: Literal["Medicine", "First aid", "Consumable", "PPE", "Oxygen", "Equipment", "Stretcher", "Transport gear", "Other"] = "Other"
    unit: str = Field(default="units", max_length=30)
    quantity_available: float = Field(ge=0)
    minimum_required: Optional[float] = Field(default=None, ge=0)
    location_type: Literal["hospital", "warehouse", "field"] = "field"
    location_ref: Optional[str] = Field(default=None, max_length=60)
    location_label: Optional[str] = Field(default=None, max_length=150)
    verified: bool = False


class ResourceUpdateIn(_B):
    quantity_available: float = Field(ge=0)
    minimum_required: Optional[float] = Field(default=None, ge=0)
    verified: bool = False


TransferStatus = Literal["Requested", "Accepted", "Ambulance Assigned", "In Transit", "Arrived", "Completed", "Cancelled"]


class TransferIn(_B):
    request_ref: Optional[str] = Field(default=None, max_length=60)
    patient_ref: str = Field(min_length=1, max_length=60, description="Opaque reference. Do NOT enter patient names.")
    from_label: Optional[str] = Field(default=None, max_length=150)
    from_hospital_id: Optional[str] = None
    to_label: Optional[str] = Field(default=None, max_length=150)
    to_hospital_id: Optional[str] = None
    ambulance_id: Optional[str] = None
    note: Optional[str] = Field(default=None, max_length=500)


class TransferStatusIn(_B):
    status: TransferStatus
    ambulance_id: Optional[str] = None
    note: Optional[str] = Field(default=None, max_length=500)


class FieldUpdateIn(_B):
    request_ref: Optional[str] = Field(default=None, max_length=60)
    update_type: Literal["acknowledged", "operation_started", "care_provided", "ambulance_dispatched",
                         "transfer_requested", "camp_established", "blocked", "completed", "other"]
    note: Optional[str] = Field(default=None, max_length=500)
    team_label: Optional[str] = Field(default=None, max_length=100)


class CoordinationIn(_B):
    to_department: Literal["Rescue", "Food & Resources", "Security"]
    related_request_ref: Optional[str] = Field(default=None, max_length=60)
    need_type: str = Field(min_length=1, max_length=150)
    details: Optional[str] = Field(default=None, max_length=800)
    priority: Literal["Normal", "Urgent"] = "Normal"
    from_ai_suggestion: bool = False


class CoordinationUpdateIn(_B):
    status: Literal["Open", "Acknowledged", "In Progress", "Completed", "Declined", "Cancelled"]
    response_note: Optional[str] = Field(default=None, max_length=500)


class ReviewIn(_B):
    decision: Literal["confirm_flag", "dismiss_flag", "needs_more_information"]
    clinically_verified: bool = False
    note: Optional[str] = Field(default=None, max_length=500)
