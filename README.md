# Smart Parking System

Django backend for parking slot tracking, revenue collection, payment processing, and enforcement alerts.

## Features
- Vehicle registration and parking session tracking
- Parking tariff calculation with grace periods and peak/event multipliers
- Payment transaction tracking
- Enforcement fines and authority alerts when payment is refused or failed
- Parking availability listing for user-facing apps

## Quick Start

```bash
source .venv/bin/activate
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

## Test

```bash
python manage.py test -v 2
```

## Environment

Set an API key for protected endpoints:

```bash
export SP_API_KEY='your-secret-key'
```

If unset, the project uses a development default key.

## API Endpoints

Protected endpoints expect `X-API-KEY`.

- `GET /api/vehicles/`
- `POST /api/vehicles/register/`
- `POST /api/parking/start/`
- `POST /api/parking/end/`
- `GET /api/parking/active/`
- `GET /api/parking/availability/`
- `GET /api/enforcement/fines/`
- `GET /api/enforcement/alerts/`
- `POST /api/payments/notify/`
- `GET /api/payments/<transaction_id>/`

## Docker

Build the image locally with:

```bash
docker build -t smartparking:latest .
```

Container runtime tooling was not available in this environment, so the image build could not be verified here.
