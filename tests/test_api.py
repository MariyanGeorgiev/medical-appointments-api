from datetime import datetime, timedelta
import os
import sys

ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, ROOT)
os.environ["DATABASE_URL"] = "sqlite:///./test_medical_appointments.db"

from fastapi.testclient import TestClient
from app.database import Base, SessionLocal, engine
from app.main import app
from app import models

client = TestClient(app)


DEFAULT_SCHEDULE = {
    str(i): [
        {"start": "08:30", "end": "12:00"},
        {"start": "13:00", "end": "18:30"},
    ]
    for i in range(5)
}
DEFAULT_SCHEDULE["5"] = [{"start": "09:00", "end": "12:30"}]
DEFAULT_SCHEDULE["6"] = []


def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def register_doctor():
    response = client.post(
        "/auth/register/doctor",
        json={
            "name": "Dr. Ivan Petrov",
            "email": "doctor@example.com",
            "password": "secret123",
            "address": "Sofia Center 1",
            "working_hours": DEFAULT_SCHEDULE,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def register_patient(doctor_id: int):
    response = client.post(
        "/auth/register/patient",
        json={
            "name": "Maria Georgieva",
            "email": "patient@example.com",
            "password": "secret123",
            "phone": "+359888123123",
            "personal_doctor_id": doctor_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def login(email: str, password: str = "secret123") -> str:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def next_weekday_at(target_weekday: int, hour: int, minute: int):
    now = datetime.utcnow()
    days_ahead = (target_weekday - now.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    dt = (now + timedelta(days=days_ahead + 2)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return dt


def test_register_login_and_create_appointment_successfully():
    reset_db()
    doctor_id = register_doctor()
    patient_id = register_patient(doctor_id)
    patient_token = login("patient@example.com")

    start_dt = next_weekday_at(0, 9, 0)
    end_dt = start_dt + timedelta(minutes=30)

    response = client.post(
        "/appointments",
        headers={"Authorization": f"Bearer {patient_token}"},
        json={
            "doctor_id": doctor_id,
            "patient_id": patient_id,
            "start_datetime": start_dt.isoformat(),
            "end_datetime": end_dt.isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "scheduled"


def test_appointment_outside_working_hours_fails():
    reset_db()
    doctor_id = register_doctor()
    patient_id = register_patient(doctor_id)
    patient_token = login("patient@example.com")

    start_dt = next_weekday_at(0, 7, 0)
    end_dt = start_dt + timedelta(minutes=30)

    response = client.post(
        "/appointments",
        headers={"Authorization": f"Bearer {patient_token}"},
        json={
            "doctor_id": doctor_id,
            "patient_id": patient_id,
            "start_datetime": start_dt.isoformat(),
            "end_datetime": end_dt.isoformat(),
        },
    )
    assert response.status_code == 400
    assert "outside doctor's working hours" in response.text


def test_appointment_overlap_fails():
    reset_db()
    doctor_id = register_doctor()
    patient_id = register_patient(doctor_id)
    patient_token = login("patient@example.com")

    start_dt = next_weekday_at(1, 10, 0)
    end_dt = start_dt + timedelta(minutes=30)

    for offset in (0, 15):
        response = client.post(
            "/appointments",
            headers={"Authorization": f"Bearer {patient_token}"},
            json={
                "doctor_id": doctor_id,
                "patient_id": patient_id,
                "start_datetime": (start_dt + timedelta(minutes=offset)).isoformat(),
                "end_datetime": (end_dt + timedelta(minutes=offset)).isoformat(),
            },
        )
        if offset == 0:
            assert response.status_code == 201, response.text
        else:
            assert response.status_code == 409, response.text


def test_cancellation_after_deadline_fails():
    reset_db()
    doctor_id = register_doctor()
    patient_id = register_patient(doctor_id)
    patient_token = login("patient@example.com")

    now = datetime.utcnow()
    target_day = now.weekday()
    start_dt = (now + timedelta(hours=13)).replace(minute=0, second=0, microsecond=0)
    if start_dt.hour < 8 or start_dt.hour > 18:
        start_dt = next_weekday_at(target_day if target_day < 5 else 0, 10, 0)
    end_dt = start_dt + timedelta(minutes=30)

    create_resp = client.post(
        "/appointments",
        headers={"Authorization": f"Bearer {patient_token}"},
        json={
            "doctor_id": doctor_id,
            "patient_id": patient_id,
            "start_datetime": start_dt.isoformat(),
            "end_datetime": end_dt.isoformat(),
        },
    )
    if create_resp.status_code != 201:
        # fallback appointment slightly further than 24h and during schedule
        start_dt = next_weekday_at(2, 10, 0)
        end_dt = start_dt + timedelta(minutes=30)
        create_resp = client.post(
            "/appointments",
            headers={"Authorization": f"Bearer {patient_token}"},
            json={
                "doctor_id": doctor_id,
                "patient_id": patient_id,
                "start_datetime": start_dt.isoformat(),
                "end_datetime": end_dt.isoformat(),
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        # move appointment manually to under 12h
        db = SessionLocal()
        appointment = db.query(models.Appointment).first()
        appointment.start_datetime = datetime.utcnow() + timedelta(hours=11)
        appointment.end_datetime = appointment.start_datetime + timedelta(minutes=30)
        db.commit()
        appointment_id = appointment.id
        db.close()
    else:
        appointment_id = create_resp.json()["id"]
        db = SessionLocal()
        appointment = db.query(models.Appointment).get(appointment_id)
        appointment.start_datetime = datetime.utcnow() + timedelta(hours=11)
        appointment.end_datetime = appointment.start_datetime + timedelta(minutes=30)
        db.commit()
        db.close()

    cancel_resp = client.patch(
        f"/appointments/{appointment_id}/cancel",
        headers={"Authorization": f"Bearer {patient_token}"},
    )
    assert cancel_resp.status_code == 400


def test_doctor_can_view_own_appointments():
    reset_db()
    doctor_id = register_doctor()
    patient_id = register_patient(doctor_id)
    patient_token = login("patient@example.com")
    doctor_token = login("doctor@example.com")

    start_dt = next_weekday_at(3, 9, 30)
    end_dt = start_dt + timedelta(minutes=30)

    create_resp = client.post(
        "/appointments",
        headers={"Authorization": f"Bearer {patient_token}"},
        json={
            "doctor_id": doctor_id,
            "patient_id": patient_id,
            "start_datetime": start_dt.isoformat(),
            "end_datetime": end_dt.isoformat(),
        },
    )
    assert create_resp.status_code == 201, create_resp.text

    list_resp = client.get("/appointments/me", headers={"Authorization": f"Bearer {doctor_token}"})
    assert list_resp.status_code == 200, list_resp.text
    body = list_resp.json()
    assert len(body) == 1
    assert body[0]["doctor_name"] == "Dr. Ivan Petrov"
    assert body[0]["patient_name"] == "Maria Georgieva"
