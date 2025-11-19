#!/bin/bash
# Deployment script for EC2
# Run this on your EC2 instance after uploading files

set -e

APP_DIR="/home/ubuntu/stt-chat-v2"
STATIC_DIR="$APP_DIR/static"

echo "Setting up STT Chat V2 deployment..."

# Create directories
mkdir -p "$APP_DIR"/{db,static/js,logs}
chmod 755 "$APP_DIR"

# Create virtual environment
if [ ! -d "$APP_DIR/venv" ]; then
    echo "Creating virtual environment..."
    python3.11 -m venv "$APP_DIR/venv"
fi

# Activate venv and install dependencies
echo "Installing Python dependencies..."
source "$APP_DIR/venv/bin/activate"
pip install --upgrade pip
pip install -r "$APP_DIR/requirements.txt"

# Initialize database if it doesn't exist
if [ ! -f "$APP_DIR/db/app.db" ]; then
    echo "Initializing database..."
    sqlite3 "$APP_DIR/db/app.db" < "$APP_DIR/schema.sql"
    echo "Database created. Remember to create admin user!"
fi

# Set permissions
chmod 600 "$APP_DIR/fastapi.env" 2>/dev/null || echo "fastapi.env not found - create it manually"
chmod 600 "$APP_DIR/db/app.db" 2>/dev/null || echo "Database permissions set"

echo "Deployment setup complete!"
echo ""
echo "Next steps:"
echo "1. Create/update $APP_DIR/fastapi.env with your configuration"
echo "2. Create systemd service: sudo cp stt-chat.service /etc/systemd/system/"
echo "3. Enable service: sudo systemctl enable stt-chat.service"
echo "4. Start service: sudo systemctl start stt-chat.service"
echo "5. Configure Caddy with updated Caddyfile"
echo "6. Reload Caddy: sudo systemctl reload caddy"

