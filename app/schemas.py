from datetime import date, datetime, time
from typing import Dict, List, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class TimeSlot(BaseModel):
    start: str
    end: str

    @field_validator("start", "end")
    @classmethod
    def validate_hhmm(cls, value: str) -> str:
        try:
            time.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Time must be in HH:MM format") from exc
        return value

    @model_validator(mode="after")
    def validate_order(self):
        if self.start >= self.end:
            raise ValueError("Slot start must be before slot end")
        return self


WeeklySchedule = Dict[str, List[TimeSlot]]


class RegisterDoctorRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=100)
    address: str = Field(min_length=3, max_length=255)
    working_hours: WeeklySchedule


class RegisterPatientRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=6, max_length=100)
    phone: str = Field(min_length=5, max_length=30)
    personal_doctor_id: int


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str


class WorkingHoursUpdateRequest(BaseModel):
    schedule: WeeklySchedule


class TemporaryScheduleChangeRequest(BaseModel):
    start_datetime: datetime
    end_datetime: datetime
    schedule_override: WeeklySchedule

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_datetime >= self.end_datetime:
            raise ValueError("start_datetime must be before end_datetime")
        return self


class PermanentScheduleChangeRequest(BaseModel):
    effective_from: date
    schedule_override: WeeklySchedule


class AppointmentCreateRequest(BaseModel):
    doctor_id: int
    patient_id: int
    start_datetime: datetime
    end_datetime: datetime

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_datetime >= self.end_datetime:
            raise ValueError("start_datetime must be before end_datetime")
        return self


class MessageResponse(BaseModel):
    message: str


class AppointmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doctor_id: int
    patient_id: int
    start_datetime: datetime
    end_datetime: datetime
    status: str
    cancelled_by_role: str | None = None
    cancelled_at: datetime | None = None


class AppointmentListItem(BaseModel):
    id: int
    start_datetime: datetime
    end_datetime: datetime
    status: str
    doctor_id: int
    doctor_name: str
    patient_id: int
    patient_name: str
    cancelled_by_role: str | None = None


class UserProfileResponse(BaseModel):
    id: int
    role: Literal["doctor", "patient"]
    email: EmailStr
