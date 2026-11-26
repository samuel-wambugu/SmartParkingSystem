# Smart Parking and Revenue Management System — Nyeri County

Django + DRF backend and a dependency-free HTML/CSS/JS frontend for county and
private parking: facility register, live occupancy, parking sessions, server-side
tariff calculation, verified payments, attendants, enforcement and revenue
reporting.

## What is in this repository

```
backend/
  SmartParkingSystem/   settings, URLs, CORS, JWT helpers
  interface/            User, UserProfile, AuditLog, Notification, auth, accounts, reports
  vehicles/             facilities, slots, vehicles, sessions, tariffs, fines, services, pricing
  payments/             PaymentTransaction, provider client, verification, cash recording
  vision/               camera detection ingestion (device API key)
frontend/
  index.html            public facility discovery + OpenStreetMap
  login.html register.html
  motorist.html         vehicles, live session, payment, history, receipts
  attendant.html        assigned facilities, live sessions, cash, collections
  admin.html            revenue, facilities, sessions, transactions, accounts, enforcement
  css/ js/ vendor/      design system, ES modules, pinned Chart.js + Leaflet
```

## Running it locally

```bash
# backend (port 8000)
cd backend
../.venv/bin/python manage.py migrate
../.venv/bin/python manage.py runserver 127.0.0.1:8000

# frontend (port 8001) — separate terminal
cd frontend
python3 -m http.server 8001 --bind 127.0.0.1
```

Open `http://localhost:8001`. The API origin defaults to `http://127.0.0.1:8000`;
override it with `window.APP_CONFIG.API_BASE_URL` or the `smartparking_api_base`
local-storage key. `SP_FRONTEND_ORIGIN` must match the frontend origin for CORS.

There is no build step and no npm dependency.

## Roles

| Role | Workspace | Scope |
|---|---|---|
| `MOTORIST` | `motorist.html` | Own vehicles, sessions, payments, receipts |
| `ATTENDANT` | `attendant.html` | Only facilities assigned to them |
| `ADMIN` | `admin.html` | Everything, including staff accounts |
| `COUNTY_ADMIN` | `admin.html` | County-wide operations and revenue, no account administration |
| `REVENUE_OFFICER` | `admin.html` | Revenue overview and transactions |
| `OPERATOR_OWNER` | `admin.html` | Own facilities, their sessions and payments |
| `ENFORCEMENT` | `admin.html` | Fines and authority alerts |

Motorists self-register at `/api/v1/auth/register/`; the endpoint always creates a
`MOTORIST` and ignores any role sent by the client. Staff accounts are created by
an `ADMIN` through `/api/accounts/upsert/`.

## API

### Public

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/auth/token/` | Sign in (JWT access + refresh) |
| POST | `/api/v1/auth/token/refresh/` | Rotate refresh token |
| POST | `/api/v1/auth/register/` | Motorist registration |
| GET | `/api/v1/facilities/` | List facilities with live availability (`q`, `town`, `category`, `available_only`) |
| GET | `/api/v1/facilities/<id>/` | Facility detail |
| GET | `/api/v1/facilities/<id>/availability/` | Capacity, occupied, available, open state |
| GET | `/api/v1/payments/<txid>/status/` | Public payment status by unguessable transaction id |

### Motorist (JWT, `MOTORIST`)

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/api/v1/me/vehicles/` | List / add own vehicles |
| DELETE | `/api/v1/me/vehicles/<plate>/` | Remove a vehicle (refused while parked) |
| GET | `/api/v1/me/sessions/` | Own session history (`status=active|history`) |
| GET | `/api/v1/me/payments/` | Own receipts |
| POST | `/api/v1/sessions/start/` | Start a session (`facility_id`, `plate_number`) |
| GET | `/api/v1/sessions/<id>/` | Read own session |
| GET | `/api/v1/sessions/<id>/quote/` | Server-computed charge breakdown |
| POST | `/api/v1/sessions/<id>/exit/` | End own session (402 while money is due) |

### Attendant (JWT, `ATTENDANT`; admins county-wide)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/attendant/facilities/` | Assigned facilities |
| GET | `/api/v1/attendant/sessions/` | Live sessions in scope |
| POST | `/api/v1/attendant/sessions/<id>/cash/` | Record the server-calculated cash amount |
| POST | `/api/v1/sessions/<id>/exit/` | Confirm exit (402 while money is due) |
| GET | `/api/v1/attendant/collections/` | Today's cash collections in scope |

### Administration

| Method | Path | Permission |
|---|---|---|
| GET | `/api/v1/admin/overview/` | ADMIN, COUNTY_ADMIN, REVENUE_OFFICER |
| GET | `/api/v1/facilities/manage/` | ADMIN, COUNTY_ADMIN, OPERATOR_OWNER |
| POST | `/api/v1/facilities/create/` | ADMIN, COUNTY_ADMIN, OPERATOR_OWNER |
| PATCH | `/api/v1/facilities/<id>/update/` | ADMIN, COUNTY_ADMIN, owning OPERATOR_OWNER |
| POST/DELETE | `/api/v1/facilities/<id>/attendants/` | ADMIN |
| GET | `/api/accounts/` | ADMIN |
| POST | `/api/accounts/upsert/` | ADMIN |
| GET | `/api/payments/` | ADMIN, COUNTY_ADMIN, REVENUE_OFFICER, OPERATOR_OWNER |
| GET | `/api/parking/active/` | ADMIN, COUNTY_ADMIN, ATTENDANT, owning OPERATOR_OWNER |
| GET | `/api/enforcement/fines/`, `/api/enforcement/alerts/` | ADMIN, COUNTY_ADMIN, ENFORCEMENT |
| GET | `/api/v1/notifications/` | Any authenticated user (own inbox) |

Legacy endpoints (`/api/parking/start/`, `/api/parking/end/`, `/api/vehicles/register/`,
`/api/reports/*`, `/api/payments/initiate/`, `/api/payments/notify/`) remain for the
vision device path and existing integrations.

## Money and integrity rules

- Amounts are `Decimal` and always computed on the server; a client-supplied amount
  is ignored. `quote` returns rate, hours, multiplier and total.
- Session start is atomic: the facility row is locked, capacity is derived from
  active sessions, and partial unique constraints guarantee one active session per
  plate and per parking slot.
- Payment callbacks require an HMAC signature over the raw body
  (`X-MPESA-SIGNATURE`, secret `SP_MPESA_CALLBACK_SECRET`) or a staff JWT. Repeated
  callbacks are idempotent; a terminal transaction cannot be re-finalised.
- Cash is recorded by an attendant with the server-calculated amount and audited;
  financial records are never deleted.
- Revenue dashboards only count `SUCCESS` transactions.

## Environment

Copy `.env.example` to `.env` at the repository root (or `backend/.env`). Production
requires `SP_SECRET_KEY`, `SP_JWT_SIGNING_KEY`, `SP_ALLOWED_HOSTS`,
`SP_FRONTEND_ORIGIN` and `SP_MPESA_CALLBACK_SECRET`.

## Tests

```bash
cd backend
../.venv/bin/python manage.py check
../.venv/bin/python manage.py test
```

The suite covers authentication and lockout, RBAC for every role, capacity races,
duplicate sessions, motorist isolation, attendant facility scoping, cash payment
idempotency, exit refusal while unpaid, verified-revenue reporting, facility CRUD and
signed payment callbacks.

## Clearly not implemented yet

- **Real M-Pesa Daraja flow.** `payments/providers.py` posts to a configured provider
  URL and marks requests `PROCESSING`; the browser polls status. Without a real
  provider and `SP_MPESA_CALLBACK_SECRET`, a payment stays unverified — this is
  deliberate, and the UI says so. Cash recording is fully implemented.
- **SMS/email delivery.** Only in-app notifications exist.
- **Reservations, per-facility QR codes, PDF export, ANPR.** Not built; the vision
  app ingests detections from an external camera service and is not ANPR.
