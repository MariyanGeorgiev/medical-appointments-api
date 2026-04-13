from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from . import auth, models, schemas, services
from .database import Base, engine, get_db

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Medical Appointments API",
    description="Course project API for personal doctor appointments.",
    version="1.0.0",
)
security = HTTPBearer()



def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> models.User:
    payload = auth.decode_access_token(credentials.credentials)
    email = payload.get("sub")
    if not email:
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user



def require_role(required_role: str):
    def checker(current_user: models.User = Depends(get_current_user)):
        if current_user.role != required_role:
            raise HTTPException(status_code=403, detail=f"Only {required_role}s can perform this action")
        return current_user

    return checker


@app.get("/")
def root():
    return {"message": "Medical Appointments API is running"}


@app.post("/auth/register/doctor", status_code=201)
def register_doctor(payload: schemas.RegisterDoctorRequest, db: Session = Depends(get_db)):
    doctor = services.register_doctor(
        db,
        name=payload.name,
        email=payload.email,
        password=payload.password,
        address=payload.address,
        working_hours=payload.working_hours,
    )
    return {"id": doctor.id, "message": "Doctor registered successfully"}


@app.post("/auth/register/patient", status_code=201)
def register_patient(payload: schemas.RegisterPatientRequest, db: Session = Depends(get_db)):
    patient = services.register_patient(
        db,
        name=payload.name,
        email=payload.email,
        password=payload.password,
        phone=payload.phone,
        personal_doctor_id=payload.personal_doctor_id,
    )
    return {"id": patient.id, "message": "Patient registered successfully"}


@app.post("/auth/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = services.authenticate_user(db, payload.email, payload.password)
    token = auth.create_access_token(subject=user.email, role=user.role)
    return schemas.TokenResponse(access_token=token, role=user.role)


@app.put("/doctors/me/working-hours")
def update_working_hours(
    payload: schemas.WorkingHoursUpdateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role("doctor")),
):
    doctor = services.get_doctor_by_user(db, current_user.id)
    services.update_doctor_working_hours(db, doctor, payload.schedule)
    return {"message": "Working hours updated successfully"}


@app.post("/doctors/me/temporary-changes", status_code=201)
def add_temporary_change(
    payload: schemas.TemporaryScheduleChangeRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role("doctor")),
):
    doctor = services.get_doctor_by_user(db, current_user.id)
    change = services.add_temporary_schedule_change(
        db,
        doctor,
        payload.start_datetime,
        payload.end_datetime,
        payload.schedule_override,
    )
    return {"id": change.id, "message": "Temporary schedule change added"}


@app.post("/doctors/me/permanent-changes", status_code=201)
def add_permanent_change(
    payload: schemas.PermanentScheduleChangeRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role("doctor")),
):
    doctor = services.get_doctor_by_user(db, current_user.id)
    change = services.add_permanent_schedule_change(
        db,
        doctor,
        payload.effective_from,
        payload.schedule_override,
    )
    return {"id": change.id, "message": "Permanent schedule change added"}


@app.post("/appointments", response_model=schemas.AppointmentResponse, status_code=201)
def create_appointment(
    payload: schemas.AppointmentCreateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if current_user.role != "patient":
        raise HTTPException(status_code=403, detail="Only patients can create appointments")
    patient = services.get_patient_by_user(db, current_user.id)
    if patient.id != payload.patient_id:
        raise HTTPException(status_code=403, detail="Patients can create appointments only for themselves")
    appointment = services.create_appointment(
        db,
        payload.doctor_id,
        payload.patient_id,
        payload.start_datetime,
        payload.end_datetime,
    )
    return appointment


@app.patch("/appointments/{appointment_id}/cancel", response_model=schemas.AppointmentResponse)
def cancel_appointment(
    appointment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return services.cancel_appointment(db, appointment_id, current_user)


@app.get("/appointments/me", response_model=list[schemas.AppointmentListItem])
def list_my_appointments(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return services.list_current_user_appointments(db, current_user)
