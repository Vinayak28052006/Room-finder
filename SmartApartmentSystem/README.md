# Smart Apartment Compatibility & AI-Powered Rental Assistant

A runnable Flask MVP for your project. It includes tenant/owner/admin roles, authentication, apartment listing and search, rule-based compatibility scoring, favourites, comparison, reviews, visit requests, maintenance request submission, and a rule-based rental assistant.

## Requirements
- Python 3.10+
- Visual Studio Code
- Internet connection for Bootstrap CDN and Google Fonts (optional; app logic runs locally)

## Run in VS Code (Windows)
1. Extract `SmartApartmentSystem.zip`.
2. Open the `SmartApartmentSystem` folder in VS Code.
3. Open Terminal → New Terminal.
4. Create a virtual environment:
   ```powershell
   py -m venv venv
   ```
5. Activate it:
   ```powershell
   .env\Scripts\Activate.ps1
   ```
   If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and activate again.
6. Install packages:
   ```powershell
   pip install -r requirements.txt
   ```
7. Copy `.env.example` to `.env` and set a strong `SECRET_KEY`.
8. Start:
   ```powershell
   python app.py
   ```
9. Open http://127.0.0.1:5000

## Demo accounts
- Admin: `admin@smartapartment.local` / `Admin@12345`
- Owner: `owner@example.com` / `Owner@12345`
- Tenant: `tenant@example.com` / `Tenant@12345`

Change demo passwords and SECRET_KEY before any real deployment. Demo accounts are only for local testing.

## Implemented
- Registration/login with password hashing and role-based access.
- Owner can create/delete apartment listings and process visit requests.
- Tenant can search/filter, save apartments, review and request visits.
- Rule-based compatibility score and apartment comparison page.
- Maintenance request submission endpoint.
- Basic rental assistant fallback.
- Sample Mysuru listings seeded automatically.

## Not yet implemented / needs external services
The complete 38-feature vision is larger than a single starter application. This MVP does **not** yet implement production-grade AI/LLM chat, live Google Maps/traffic APIs, verified safety/noise data, roommate matching, real-time chat, WebRTC video, rent prediction ML, 360° tours, document verification, agreement storage/reminders, email/SMS notifications, report moderation, or production admin workflows. API keys and service configuration are required for integrations. Do not treat estimated commute/noise/safety fields as verified facts.

## Before public deployment
- Replace the development secret and demo credentials.
- Disable debug mode.
- Add CSRF protection to every state-changing form (Flask-WTF is included as a dependency but not yet wired to all forms).
- Validate image content, not only file extension; store uploads outside the public path or serve safely.
- Add rate limiting, email verification, password reset, audit logs, backups, HTTPS, privacy/consent controls, and automated tests.
- Use PostgreSQL or another managed database for multi-user production deployment.
