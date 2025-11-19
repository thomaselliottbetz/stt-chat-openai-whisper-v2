# Version 1 to Version 2 Migration Checklist

This checklist provides a systematic reference for migrating the Speech-to-Text Chat Application
from Version 1 (AWS Lambda-based) to Version 2 (Modal GPU-based) on an existing EC2 instance.
Follow each section sequentially to ensure a complete and successful migration.

## Pre-Migration

- [ ] Modal account created
- [ ] Modal CLI installed and authenticated
- [ ] Modal secret created: `modal secret create stt-secrets MODAL_SHARED_SECRET=<secret>`
- [ ] Modal app deployed: `cd modal && modal deploy modal_app.py`
- [ ] Modal endpoint URL obtained and saved

## Backup V1 (Critical!)

- [ ] Backup `/opt/transcribe/app.py` → `/opt/transcribe/backup-v1/`
- [ ] Backup `/var/www/html/index.html` → `/opt/transcribe/backup-v1/`
- [ ] Backup `/var/www/html/main.js` → `/opt/transcribe/backup-v1/`
- [ ] Backup `/etc/caddy/Caddyfile` → `/opt/transcribe/backup-v1/`
- [ ] Backup database: `sudo cp /opt/transcribe/db/chatdatabase.db /opt/transcribe/backup-v1/`

## Upload V2 Files

### Backend (`/opt/transcribe/`)
- [ ] Upload `app.py` (replaces V1)
- [ ] Upload `requirements.txt` (updated)
- [ ] Upload `schema.sql` (reference)

### Frontend (`/var/www/html/`)
- [ ] Upload `index.html` (replaces V1)
- [ ] Upload `chat.html` (NEW)
- [ ] Upload `main.css` (updated)
- [ ] Create `js/` directory: `sudo mkdir -p /var/www/html/js`
- [ ] Upload `js/login.js`
- [ ] Upload `js/chat.js`

## Configuration

- [ ] Update `/opt/transcribe/fastapi.env`:
  - [ ] `SHARED_SECRET` (keep existing or generate new)
  - [ ] `MODAL_SHARED_SECRET` (from Modal secret)
  - [ ] `MODAL_URL` (from Modal deployment)
  - [ ] `DATABASE_PATH=/opt/transcribe/db/chatdatabase.db`
  - [ ] `ADMIN_USERNAME=admin`

- [ ] Update Python dependencies:
  ```bash
  cd /opt/transcribe
  source venv/bin/activate  # or create venv if needed
  pip install -r requirements.txt
  ```

- [ ] Update `/etc/caddy/Caddyfile`:
  - [ ] Remove `/transcription-callback` route
  - [ ] Add `/chat` route for chat.html
  - [ ] Keep `/api/*` and `/ws` routes

- [ ] Update systemd service (if exists):
  - [ ] Update paths to `/opt/transcribe`
  - [ ] Create logs directory: `sudo mkdir -p /opt/transcribe/logs`

## Restart Services

- [ ] Restart FastAPI service: `sudo systemctl restart <service-name>`
- [ ] Reload Caddy: `sudo systemctl reload caddy`
- [ ] Verify services running: `sudo systemctl status <service-name>`

## Verification

- [ ] Homepage loads: `https://yourdomain.com/`
- [ ] Chat page loads: `https://yourdomain.com/chat.html`
- [ ] Login works
- [ ] Audio recording works
- [ ] Transcription appears in textarea
- [ ] WebSocket messages work
- [ ] Admin chat selector works (if admin)

## Rollback Procedure

In the event of migration issues or unexpected behavior, the following rollback procedure
will restore the system to the previous Version 1 state:
```bash
# Restore V1 files
sudo cp /opt/transcribe/backup-v1/app.py /opt/transcribe/
sudo cp /opt/transcribe/backup-v1/index.html /var/www/html/
sudo cp /opt/transcribe/backup-v1/main.js /var/www/html/
sudo cp /opt/transcribe/backup-v1/Caddyfile /etc/caddy/
sudo systemctl restart <service-name>
sudo systemctl reload caddy
```

