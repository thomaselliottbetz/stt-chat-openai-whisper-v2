# EC2 Deployment Guide - Version 2 Migration

This comprehensive deployment guide provides step-by-step instructions for migrating
the Speech-to-Text Chat Application from Version 1 (AWS Lambda-based) to Version 2
(Modal GPU-based) on an existing AWS EC2 instance. The guide assumes familiarity with
Linux system administration, Python virtual environments, and web server configuration.

## Existing V1 Directory Structure

Your current V1 deployment uses:
```
/opt/transcribe/                   # FastAPI backend location
├── app.py                         # V1 FastAPI backend (to be replaced)
├── db/
│   └── chatdatabase.db            # Existing SQLite database
└── (other V1 files)

/var/www/html/                     # Frontend files (served by Caddy)
├── index.html                     # V1 frontend (to be replaced)
├── main.css
└── main.js                        # V1 JS (to be replaced)

/etc/caddy/Caddyfile               # Caddy configuration (to be updated)
```

## V2 Directory Structure (Migration)

For V2, we'll update files in place:
```
/opt/transcribe/                   # FastAPI backend (same location)
├── app.py                         # V2 FastAPI backend (replaces V1)
├── requirements.txt               # Updated dependencies
├── schema.sql                     # Database schema (for reference)
├── fastapi.env                    # Environment variables (create/update)
├── db/
│   └── chatdatabase.db            # Existing database (compatible)
└── logs/                          # Application logs (create if needed)
    └── app.log

/var/www/html/                     # Frontend files (same location)
├── index.html                     # V2 homepage (replaces V1)
├── chat.html                      # NEW: V2 chat application
├── main.css                       # Updated styles
└── js/                            # NEW: Modular JavaScript
    ├── login.js
    └── chat.js

/etc/caddy/Caddyfile               # Updated Caddy configuration
```

## Step-by-Step Deployment

### 1. Prepare EC2 Instance

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install Python 3.11+, SQLite, and other dependencies
sudo apt install -y python3.11 python3.11-venv python3-pip sqlite3

# Install Caddy
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update
sudo apt install -y caddy
```

### 2. Backup V1 Files (Important!)

```bash
# Backup existing V1 files
sudo mkdir -p /opt/transcribe/backup-v1
sudo cp /opt/transcribe/app.py /opt/transcribe/backup-v1/
sudo cp /var/www/html/index.html /opt/transcribe/backup-v1/
sudo cp /var/www/html/main.js /opt/transcribe/backup-v1/
sudo cp /etc/caddy/Caddyfile /opt/transcribe/backup-v1/

# Backup database
sudo cp /opt/transcribe/db/chatdatabase.db /opt/transcribe/backup-v1/chatdatabase.db.backup
```

### 3. Upload V2 Application Files

**Backend files** - Upload to `/opt/transcribe/`:
- `app.py` (replaces V1 app.py)
- `requirements.txt` (updated dependencies)
- `schema.sql` (for reference - database is already compatible)

**Frontend files** - Upload to `/var/www/html/`:
- `index.html` (replaces V1 index.html)
- `chat.html` (NEW - V2 chat application)
- `main.css` (updated styles)
- Create `js/` directory: `sudo mkdir -p /var/www/html/js`
- Upload `js/login.js` and `js/chat.js` to `/var/www/html/js/`

**Note**: The existing database at `/opt/transcribe/db/chatdatabase.db` is compatible and will be used.

### 4. Set Up Python Environment

```bash
cd /opt/transcribe

# Check if virtual environment exists (V1 might have used system Python)
# If you have a venv, activate it. Otherwise create one:
if [ ! -d "venv" ]; then
    python3 -m venv venv
fi
source venv/bin/activate

# Install/update dependencies (V2 removes boto3, adds httpx)
pip install --upgrade pip
pip install -r requirements.txt
```

### 5. Configure Environment Variables

```bash
# Check if fastapi.env exists from V1
# If it exists, update it. If not, create it:
sudo nano /opt/transcribe/fastapi.env
```

**Update or create** with V2 configuration:
```env
SHARED_SECRET=<your-existing-secret-or-generate-new>
MODAL_SHARED_SECRET=<your-modal-shared-secret>
MODAL_URL=https://<workspace>--stt-whisper-v2-transcribe.modal.run
DATABASE_PATH=/opt/transcribe/db/chatdatabase.db
ADMIN_USERNAME=admin
```

**Important**: 
- Use your existing database path: `/opt/transcribe/db/chatdatabase.db`
- Keep your existing `SHARED_SECRET` if you want to maintain session compatibility
- Or generate a new one: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`

### 6. Database Migration

**Good news**: V2 uses the same database schema as V1, so no migration needed!

The existing database at `/opt/transcribe/db/chatdatabase.db` is compatible. Just verify it exists:
```bash
ls -la /opt/transcribe/db/chatdatabase.db
```

If you need to recreate the schema (not recommended if you have data):
```bash
# BACKUP FIRST!
sudo cp /opt/transcribe/db/chatdatabase.db /opt/transcribe/db/chatdatabase.db.backup
sqlite3 /opt/transcribe/db/chatdatabase.db < /opt/transcribe/schema.sql
```

### 7. Update Systemd Service for FastAPI

Check if you have an existing service:
```bash
sudo systemctl list-units | grep -i transcribe
# Or check common service names:
ls /etc/systemd/system/*.service | grep -i transcribe
```

**If you have an existing service**, update it:
```bash
sudo nano /etc/systemd/system/<your-service-name>.service
```

**If you need to create a new service**, use:
```bash
sudo nano /etc/systemd/system/transcribe.service
```

Service configuration (update paths to match your setup):
```ini
[Unit]
Description=STT Chat FastAPI Application V2
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/transcribe
Environment="PATH=/opt/transcribe/venv/bin"
ExecStart=/opt/transcribe/venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=10
StandardOutput=append:/opt/transcribe/logs/app.log
StandardError=append:/opt/transcribe/logs/app.log

[Install]
WantedBy=multi-user.target
```

**Create logs directory:**
```bash
sudo mkdir -p /opt/transcribe/logs
```

**Reload and restart service:**
```bash
sudo systemctl daemon-reload
sudo systemctl restart <your-service-name>.service
# Or if new:
sudo systemctl enable transcribe.service
sudo systemctl start transcribe.service
sudo systemctl status transcribe.service
```

### 8. Update Caddy Configuration

Backup existing Caddyfile:
```bash
sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.v1-backup
```

Update Caddyfile:
```bash
sudo nano /etc/caddy/Caddyfile
```

**Update your existing Caddyfile** - Remove V1 routes and add V2 routes:
```caddy
yourdomain.com, www.yourdomain.com {
    root * /var/www/html

    # Route /chat to chat.html (V2)
    route /chat {
        try_files {path} /chat.html
    }

    # API endpoints (FastAPI backend)
    reverse_proxy /api/* 127.0.0.1:8000
    reverse_proxy /ws 127.0.0.1:8000

    # Static file server for frontend
    file_server

    # Logging
    log {
        output file /var/log/caddy/application.log
        format json
    }
}
```

**Important changes from V1:**
- Removed `/transcription-callback` route (no longer needed)
- Added `/chat` route for V2 chat.html
- Keep `/api/*` and `/ws` routes (same as V1)

Validate and reload Caddy:
```bash
# Validate Caddyfile syntax
sudo caddy validate --config /etc/caddy/Caddyfile

# Reload Caddy (no downtime)
sudo systemctl reload caddy

# Or restart if needed
sudo systemctl restart caddy
```

### 9. Set Up Firewall (if needed)

```bash
# Allow HTTP/HTTPS
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp

# Allow SSH (if not already)
sudo ufw allow 22/tcp

# Enable firewall
sudo ufw enable
```

### 10. Verify Deployment

1. **Check FastAPI service:**
   ```bash
   sudo systemctl status <your-service-name>.service
   # Or: sudo systemctl status transcribe.service
   tail -f /opt/transcribe/logs/app.log
   ```

2. **Test API endpoint:**
   ```bash
   curl http://localhost:8000/api/me
   # Should return 401 (not authenticated, which is expected)
   ```

3. **Check Caddy:**
   ```bash
   sudo systemctl status caddy
   sudo tail -f /var/log/caddy/application.log
   ```

4. **Access in browser:**
   - Homepage: `https://yourdomain.com/` (should show V2 homepage with "Try V2 Chat" link)
   - Chat: `https://yourdomain.com/chat.html` (V2 chat application)

5. **Test V2 features:**
   - Login should trigger Modal warmup
   - Audio recording should send to `/api/stt` (not S3)
   - Transcription should appear in textarea via WebSocket

## Maintenance Commands

### View Logs
```bash
# FastAPI logs
tail -f /opt/transcribe/logs/app.log

# Caddy logs
sudo tail -f /var/log/caddy/application.log

# Systemd service logs
sudo journalctl -u <your-service-name>.service -f
# Or: sudo journalctl -u transcribe.service -f
```

### Restart Services
```bash
# Restart FastAPI
sudo systemctl restart <your-service-name>.service

# Restart Caddy
sudo systemctl restart caddy

# Reload Caddy (no downtime)
sudo systemctl reload caddy
```

### Update Application

1. Upload new files to `/opt/transcribe/` and `/var/www/html/`
2. Restart service:
   ```bash
   sudo systemctl restart <your-service-name>.service
   ```

### Database Backup

```bash
# Backup database (use your existing database name)
sudo cp /opt/transcribe/db/chatdatabase.db /opt/transcribe/db/chatdatabase.db.backup.$(date +%Y%m%d)

# Or use SQLite backup command
sqlite3 /opt/transcribe/db/chatdatabase.db ".backup /opt/transcribe/db/chatdatabase.db.backup"
```

## Security Notes

1. **File Permissions:**
   ```bash
   # Protect environment file
   sudo chmod 600 /opt/transcribe/fastapi.env
   
   # Protect database
   sudo chmod 600 /opt/transcribe/db/chatdatabase.db
   
   # Ensure proper ownership
   sudo chown root:root /opt/transcribe/fastapi.env
   ```

2. **Environment Variables:**
   - Never commit `fastapi.env` to git
   - Use strong secrets for `SHARED_SECRET` and `MODAL_SHARED_SECRET`
   - Rotate secrets periodically

3. **Database:**
   - Regular backups recommended
   - Consider automated backup script

## Troubleshooting

### FastAPI not starting
- Check logs: `sudo journalctl -u <your-service-name>.service -n 50`
- Verify environment file exists: `ls -la /opt/transcribe/fastapi.env`
- Check database path is correct: `ls -la /opt/transcribe/db/chatdatabase.db`
- Verify Python dependencies installed: `pip list | grep -E "fastapi|httpx|uvicorn"`
- Check if port 8000 is in use: `sudo lsof -i :8000`

### Caddy not serving files
- Check Caddyfile syntax: `sudo caddy validate --config /etc/caddy/Caddyfile`
- Verify file paths in Caddyfile match actual locations
- Check Caddy logs: `sudo journalctl -u caddy -n 50`

### WebSocket not working
- Verify FastAPI is running on port 8000
- Check Caddy reverse proxy configuration
- Test WebSocket connection: `wscat -c wss://yourdomain.com/ws`

### Modal service errors
- Verify `MODAL_URL` is correct in `fastapi.env`
- Check `MODAL_SHARED_SECRET` matches Modal secret
- Test Modal endpoint directly (if accessible)

