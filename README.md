# Smart Parking System

The repository is split into three clear areas now:

- `backend/` contains the Django application, database, and server configuration.
- `frontend/common/` contains the shared stylesheet and the role guide.
- `frontend/Admin/`, `frontend/Attedant/`, and `frontend/Client/` contain the role-specific pages.

The frontend is intentionally not connected to the backend. It is a readable UI scaffold you can open directly in a browser.

## Backend

The backend remains the API-driven Django project for parking operations, user accounts, payments, and enforcement workflows.

### What It Does

- Registers vehicles and tracks whether they are inside the yard.
- Starts and ends parking sessions against available parking slots.
- Calculates parking charges using an active tariff, grace periods, and optional peak/event multipliers.
- Creates payment transactions and updates them when payment providers send notifications.
- Escalates unpaid or failed payments into enforcement fines and authority alerts.
- Supports user authentication and role-based account access for drivers, attendants, and admins.
- Provides admin reports for revenue, occupancy, alerts, unpaid fines, and payment history.

### Backend Run

```bash
cd backend
source ../.venv/bin/activate
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

### Backend Testing

```bash
cd backend
Protected endpoints expect `X-API-KEY`.

Set a custom key with:
 - `GET /api/parking/locations/` (public discovery; filter with `town`, `latitude`, `longitude`, and `radius_km`)
 - `GET /api/parking/sessions/<session_id>/?access_token=...` (anonymous driver's live timer and amount estimate)

### API Endpoints

- `POST /api/auth/login/`
- `POST /api/auth/logout/`
- `GET /api/auth/me/`
- `GET /api/accounts/`
- `POST /api/accounts/upsert/`
- `GET /api/accounts/<username>/`

Parking and vehicles:

- `GET /api/vehicles/`
- `POST /api/vehicles/register/`
- `POST /api/parking/start/`
- `POST /api/parking/end/`
- `GET /api/parking/active/`
- `GET /api/parking/availability/`

Computer vision integration:

- `POST /api/vision/detections/`
- `GET /api/vision/status/`

The vision endpoint accepts a detector result such as:

```json
{
	"camera_id": "gate-a",
	"frame_id": "frame-1001",
	"detections": [
		{
			"slot_id": "SLOT_TEST",
			"plate_number": "KCA 123A",
			"object_type": "vehicle",
			"occupied": true,
			"confidence": 0.97
		}
	]
}
```

Send it with `X-API-KEY`. The backend stores each observation, updates a matching
parking slot, and updates the recognized vehicle's `is_inside_yard` flag. With a
plate, slot, and occupancy value, it also reconciles the driver's parking
session. Configure confidence thresholds in the detector before sending results.
```bash
export SP_VISION_STREAM_URL='rtsp://camera-host/stream'
export SP_VISION_MODEL_URL='http://model-host:9000/detect'
python vision/stream_worker.py
```

 - `GET /api/reports/summary/?period=day|month|year|all`

- `GET /api/enforcement/fines/`
- `GET /api/enforcement/alerts/`
- `PATCH /api/enforcement/alerts/<alert_id>/acknowledge/`
- `PATCH /api/enforcement/alerts/<alert_id>/resend/`

Payments:
- `POST /api/payments/notify/`
- `GET /api/payments/`
- `GET /api/payments/<txid>/`
- `GET /api/reports/summary/`
- `GET /api/reports/payments/`
- `GET /api/reports/alerts/`
- `GET /api/reports/occupancy/`
- `GET /api/reports/fines/unpaid/`

## Frontend

The frontend is organized by role. Start with `frontend/common/index.html` to see the shared guide and the role map, then open the role folder that matches the experience you want to review.

Shared assets:

When a detection contains a plate, slot, and `occupied: true`, the system records
an entry session automatically. A later detection for that plate and slot with
`occupied: false` closes the session. If there is no recorded payment, the system
creates an enforcement fine and authority alert. This gives the authority app a
record of entries, unpaid exits, active vehicles, and collected payments.

For a new parking site, create a `ParkingLocation` in Django admin with its
ownership (`PRIVATE` or `COUNTY`), town, coordinates, address, directions URL,
hourly rate, and slots. The public location endpoint then returns the price,
empty-slot count, and map link without requiring a driver account.

- `frontend/common/index.html`
- `frontend/common/assets/css/styles.css`

Role folders:

- `frontend/Admin/`
- `frontend/Attedant/`
- `frontend/Client/`

The admin area focuses on accounts, role changes, reports, and alerts. The attendant area focuses on vehicle intake, parking sessions, slot control, and enforcement. The driver area focuses on self-service access, personal vehicles, and payments.

## Docker

Build the backend image locally with:

```bash
cd backend
docker build -t smartparking:latest .
```
