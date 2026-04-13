# Medical Appointments API

REST API for booking visits with personal doctors.

## Features
- Doctor registration
- Patient registration
- JWT authentication
- Update doctor weekly working hours
- Add temporary schedule change
- Add permanent schedule change
- Create appointment
- Cancel appointment
- List current user's appointments
- Automated tests

## Tech stack
- FastAPI
- SQLAlchemy
- SQLite (default, easy local run)
- JWT auth
- Pytest

## Project structure
```text
app/
  auth.py
  database.py
  main.py
  models.py
  schemas.py
  services.py
tests/
  test_api.py
docs/
  course_project_documentation.pdf
```

## Run locally
```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open API docs at:
- http://127.0.0.1:8000/docs
- http://127.0.0.1:8000/redoc

## Test
```bash
pytest -q
```

## Default database
The app uses `medical_appointments.db` in the project root by default.

You can override it with:
```bash
set DATABASE_URL=sqlite:///./custom.db
```

## Main endpoints
### Public
- `POST /auth/register/doctor`
- `POST /auth/register/patient`
- `POST /auth/login`

### Authenticated
- `PUT /doctors/me/working-hours`
- `POST /doctors/me/temporary-changes`
- `POST /doctors/me/permanent-changes`
- `POST /appointments`
- `PATCH /appointments/{appointment_id}/cancel`
- `GET /appointments/me`

## Working hours payload example
```json
{
  "schedule": {
    "0": [
      {"start": "08:30", "end": "12:00"},
      {"start": "13:00", "end": "18:30"}
    ],
    "1": [
      {"start": "08:30", "end": "12:00"},
      {"start": "13:00", "end": "18:30"}
    ],
    "2": [
      {"start": "08:30", "end": "12:00"},
      {"start": "13:00", "end": "18:30"}
    ],
    "3": [
      {"start": "08:30", "end": "12:00"},
      {"start": "13:00", "end": "18:30"}
    ],
    "4": [
      {"start": "08:30", "end": "12:00"},
      {"start": "13:00", "end": "18:30"}
    ],
    "5": [
      {"start": "09:00", "end": "12:30"}
    ],
    "6": []
  }
}
```

## Business rules implemented
- Patient can book only with their personal doctor.
- Appointment must be fully inside doctor's active working hours.
- Appointment must be created at least 24 hours before it starts.
- Appointments for the same doctor cannot overlap.
- Patient or doctor can cancel the appointment.
- Cancellation is allowed only up to 12 hours before the appointment starts.
- Temporary schedule changes cannot overlap and only one can affect a doctor at a given time.
- Permanent schedule changes must start at least 7 days in the future.

## Notes
- Default setup uses SQLite for simpler evaluation and local run.
- The code is structured in layers: API, services, persistence, models, schemas.
