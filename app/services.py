from __future__ import annotations
from datetime import date, datetime, time, timedelta
from typing import Iterable
from fastapi import HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session
from . import auth, models


def parse_time(value: str) -> time:
    return time.fromisoformat(value)



def normalize_schedule(schedule: dict) -> dict:
    normalized = {}
    for day in range(7):
        day_key = str(day)
        raw_slots = schedule.get(day_key, [])
        slots = []
        for slot in raw_slots:
            if hasattr(slot, "model_dump"):
                slot = slot.model_dump()
            elif hasattr(slot, "dict"):
                slot = slot.dict()
            slots.append({"start": slot["start"], "end": slot["end"]})
        normalized[day_key] = sorted(slots, key=lambda x: x["start"])
        previous_end = None
        for slot in normalized[day_key]:
            start = parse_time(slot["start"])
            end = parse_time(slot["end"])
            if start >= end:
                raise HTTPException(status_code=400, detail="Invalid working-hours slot order")
            if previous_end and start < previous_end:
                raise HTTPException(status_code=400, detail="Working-hours slots cannot overlap")
            previous_end = end
    return normalized



def create_user(db: Session, email: str, password: str, role: str) -> models.User:
    existing = db.query(models.User).filter(models.User.email == email).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")
    user = models.User(email=email, password_hash=auth.hash_password(password), role=role)
    db.add(user)
    db.flush()
    return user



def register_doctor(db: Session, *, name: str, email: str, password: str, address: str, working_hours: dict):
    schedule = normalize_schedule(working_hours)
    user = create_user(db, email=email, password=password, role="doctor")
    doctor = models.Doctor(user_id=user.id, name=name, email=email, address=address, weekly_schedule=schedule)
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    return doctor



def register_patient(db: Session, *, name: str, email: str, password: str, phone: str, personal_doctor_id: int):
    doctor = db.query(models.Doctor).filter(models.Doctor.id == personal_doctor_id).first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Personal doctor not found")
    user = create_user(db, email=email, password=password, role="patient")
    patient = models.Patient(
        user_id=user.id,
        name=name,
        email=email,
        phone=phone,
        personal_doctor_id=personal_doctor_id,
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    return patient



def authenticate_user(db: Session, email: str, password: str):
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user or not auth.verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return user



def get_doctor_by_user(db: Session, user_id: int) -> models.Doctor:
    doctor = db.query(models.Doctor).filter(models.Doctor.user_id == user_id).first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor profile not found")
    return doctor



def get_patient_by_user(db: Session, user_id: int) -> models.Patient:
    patient = db.query(models.Patient).filter(models.Patient.user_id == user_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient profile not found")
    return patient



def update_doctor_working_hours(db: Session, doctor: models.Doctor, schedule: dict):
    doctor.weekly_schedule = normalize_schedule(schedule)
    db.commit()
    db.refresh(doctor)
    return doctor



def add_temporary_schedule_change(db: Session, doctor: models.Doctor, start_datetime: datetime, end_datetime: datetime, schedule_override: dict):
    schedule = normalize_schedule(schedule_override)
    overlap = db.query(models.TemporaryScheduleChange).filter(
        models.TemporaryScheduleChange.doctor_id == doctor.id,
        models.TemporaryScheduleChange.start_datetime < end_datetime,
        models.TemporaryScheduleChange.end_datetime > start_datetime,
    ).first()
    if overlap:
        raise HTTPException(status_code=409, detail="Temporary schedule change overlaps with an existing one")
    change = models.TemporaryScheduleChange(
        doctor_id=doctor.id,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        schedule_override=schedule,
    )
    db.add(change)
    db.commit()
    db.refresh(change)
    return change



def add_permanent_schedule_change(db: Session, doctor: models.Doctor, effective_from: date, schedule_override: dict):
    if effective_from < (datetime.utcnow().date() + timedelta(days=7)):
        raise HTTPException(status_code=400, detail="Permanent change must start at least 7 days in the future")
    schedule = normalize_schedule(schedule_override)
    change = models.PermanentScheduleChange(
        doctor_id=doctor.id,
        effective_from=effective_from,
        schedule_override=schedule,
    )
    db.add(change)
    db.commit()
    db.refresh(change)
    return change



def get_effective_schedule(db: Session, doctor: models.Doctor, start_dt: datetime, end_dt: datetime) -> dict:
    temp_change = db.query(models.TemporaryScheduleChange).filter(
        models.TemporaryScheduleChange.doctor_id == doctor.id,
        models.TemporaryScheduleChange.start_datetime <= start_dt,
        models.TemporaryScheduleChange.end_datetime >= end_dt,
    ).first()
    if temp_change:
        return temp_change.schedule_override

    permanent_change = db.query(models.PermanentScheduleChange).filter(
        models.PermanentScheduleChange.doctor_id == doctor.id,
        models.PermanentScheduleChange.effective_from <= start_dt.date(),
    ).order_by(models.PermanentScheduleChange.effective_from.desc()).first()
    if permanent_change:
        return permanent_change.schedule_override
    return doctor.weekly_schedule



def is_inside_schedule(schedule: dict, start_dt: datetime, end_dt: datetime) -> bool:
    if start_dt.date() != end_dt.date():
        return False
    day_slots = schedule.get(str(start_dt.weekday()), [])
    for slot in day_slots:
        slot_start = datetime.combine(start_dt.date(), parse_time(slot["start"]))
        slot_end = datetime.combine(start_dt.date(), parse_time(slot["end"]))
        if start_dt >= slot_start and end_dt <= slot_end:
            return True
    return False



def ensure_appointment_rules(db: Session, doctor: models.Doctor, patient: models.Patient, start_dt: datetime, end_dt: datetime):
    if patient.personal_doctor_id != doctor.id:
        raise HTTPException(status_code=403, detail="Patient can only book with their personal doctor")
    if start_dt < datetime.utcnow() + timedelta(hours=24):
        raise HTTPException(status_code=400, detail="Appointment must be created at least 24 hours in advance")
    schedule = get_effective_schedule(db, doctor, start_dt, end_dt)
    if not is_inside_schedule(schedule, start_dt, end_dt):
        raise HTTPException(status_code=400, detail="Appointment is outside doctor's working hours")
    overlap = db.query(models.Appointment).filter(
        models.Appointment.doctor_id == doctor.id,
        models.Appointment.status == "scheduled",
        models.Appointment.start_datetime < end_dt,
        models.Appointment.end_datetime > start_dt,
    ).first()
    if overlap:
        raise HTTPException(status_code=409, detail="Appointment overlaps with another appointment")



def create_appointment(db: Session, doctor_id: int, patient_id: int, start_dt: datetime, end_dt: datetime):
    doctor = db.query(models.Doctor).filter(models.Doctor.id == doctor_id).first()
    patient = db.query(models.Patient).filter(models.Patient.id == patient_id).first()
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    ensure_appointment_rules(db, doctor, patient, start_dt, end_dt)
    appointment = models.Appointment(
        doctor_id=doctor_id,
        patient_id=patient_id,
        start_datetime=start_dt,
        end_datetime=end_dt,
        status="scheduled",
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    return appointment



def cancel_appointment(db: Session, appointment_id: int, current_user: models.User):
    appointment = db.query(models.Appointment).filter(models.Appointment.id == appointment_id).first()
    if not appointment:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if appointment.status == "cancelled":
        raise HTTPException(status_code=400, detail="Appointment is already cancelled")
    if appointment.start_datetime < datetime.utcnow() + timedelta(hours=12):
        raise HTTPException(status_code=400, detail="Cancellation is allowed only up to 12 hours before start")

    allowed = False
    if current_user.role == "doctor":
        doctor = get_doctor_by_user(db, current_user.id)
        allowed = appointment.doctor_id == doctor.id
    elif current_user.role == "patient":
        patient = get_patient_by_user(db, current_user.id)
        allowed = appointment.patient_id == patient.id

    if not allowed:
        raise HTTPException(status_code=403, detail="You cannot cancel this appointment")

    appointment.status = "cancelled"
    appointment.cancelled_by_role = current_user.role
    appointment.cancelled_at = datetime.utcnow()
    db.commit()
    db.refresh(appointment)
    return appointment



def list_current_user_appointments(db: Session, current_user: models.User):
    if current_user.role == "doctor":
        doctor = get_doctor_by_user(db, current_user.id)
        items = db.query(models.Appointment).filter(models.Appointment.doctor_id == doctor.id).order_by(models.Appointment.start_datetime).all()
    else:
        patient = get_patient_by_user(db, current_user.id)
        items = db.query(models.Appointment).filter(models.Appointment.patient_id == patient.id).order_by(models.Appointment.start_datetime).all()

    result = []
    for item in items:
        result.append(
            {
                "id": item.id,
                "start_datetime": item.start_datetime,
                "end_datetime": item.end_datetime,
                "status": item.status,
                "doctor_id": item.doctor_id,
                "doctor_name": item.doctor.name,
                "patient_id": item.patient_id,
                "patient_name": item.patient.name,
                "cancelled_by_role": item.cancelled_by_role,
            }
        )
    return result
