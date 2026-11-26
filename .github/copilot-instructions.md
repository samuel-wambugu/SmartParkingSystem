# Project rules
Backend: Django + Django REST Framework (API only, no templates), PostgreSQL,
SimpleJWT auth, Celery. Frontend: separate frontend/ folder, vanilla HTML/CSS/JS
(ES modules) plus pinned Chart.js and Leaflet. No frameworks, no build step.

## Roles
ADMIN, COUNTY_ADMIN, REVENUE_OFFICER, ENFORCEMENT, ATTENDANT, OPERATOR_OWNER,
MOTORIST. Motorists self-register and are always created with the MOTORIST role;
never allow a self-registered account to choose a staff role. Permissions are
enforced in the backend from the database role, never from token claims or the
frontend.

## API contract
- docs/openapi.yml is the source of truth. Never invent endpoints or field names.
- If a backend change affects the API, regenerate the schema and update
  js/endpoints.js and affected pages in the same change.
- Every backend change includes or updates tests.
- Money is Decimal on the backend, formatted "KES 1,250.00" on the frontend, and
  never calculated on the frontend.

## Frontend architecture
- All requests go through js/api.js; endpoints are named functions in
  js/endpoints.js. No raw URLs or mock data in pages.
- Auth in js/auth.js; every protected page calls guardRoute({ allowedRoles }).
- One JS file per page in js/pages/. Shared UI in js/components/.
- Every page has loading, empty and error states.

## Design system (css/tokens.css)
- Primary #0F766E, accent #F59E0B, danger #DC2626, success #16A34A
- Background #F8FAFC, white cards, slate neutrals, font Inter
- Spacing 4/8/12/16/24/32/48, radius 12px, soft shadows
- Mobile-first, CSS Grid/Flexbox, no inline styles, accessible (labels, focus,
  contrast), plates uppercase (KDA 123A), realistic Kenyan sample data only