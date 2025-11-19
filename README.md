# Speech-To-Text Chat Application V2

A production-ready real-time chat application featuring GPU-accelerated speech-to-text transcription using OpenAI's Whisper large-v2 model. The application facilitates secure communication between administrators and invited users through an invite-only registration system.

## 🔒 Security Notice

**This is a public repository. All sensitive configuration (secrets, credentials, API keys) must be provided via environment variables. Never commit:**
- `fastapi.env` files with actual values
- Database files (`.db`, `.sqlite`)
- Any files containing secrets or credentials

See [SECURITY.md](SECURITY.md) for security best practices.

## Version 2 Enhancements

This version represents a significant architectural improvement over the previous AWS Lambda-based implementation:

- **Modal GPU Service**: Migrated from AWS Lambda to Modal's GPU infrastructure, providing enhanced transcription accuracy and reduced latency through dedicated GPU resources
- **Synchronous Transcription**: Implemented direct audio upload architecture via `/api/stt` endpoint, eliminating asynchronous callback complexity
- **Frontend Architecture**: Restructured into a two-page application with separated concerns: landing page (`index.html`) and chat interface (`chat.html`)
- **Modular Codebase**: Refactored JavaScript into discrete modules (`js/login.js` and `js/chat.js`) for improved maintainability and code organization
- **Infrastructure Simplification**: Removed all AWS dependencies (Lambda, S3, boto3), reducing operational complexity
- **Performance Optimization**: Implemented automatic model warmup on user login to minimize cold-start latency

## Features

- **Real-time Messaging**: WebSocket-based chat with instant message delivery
- **Speech-to-Text**: Voice messages transcribed using OpenAI's Whisper large-v2 model via Modal GPU service
- **User Authentication**: Secure login with bcrypt password hashing
- **Invite-Only Registration**: Controlled access via invitation codes
- **Admin Interface**: Admin can manage multiple one-on-one conversations
- **Message History**: Infinite scroll pagination for chat history
- **Read Status**: Track when chats were last viewed
- **Session Expiration**: Server-side enforcement of session expiration

## Architecture

### Frontend
- **Two-Page Structure**: 
  - `index.html` - Landing page with "Try V2 Chat" link
  - `chat.html` - Full chat application (admin + regular users)
- **Modular JavaScript**:
  - `js/login.js` - Login, invite validation, registration
  - `js/chat.js` - Chat functionality, WebSocket, recording, admin features
- **WebSocket**: Real-time bidirectional communication
- **MediaRecorder API**: Browser-based audio recording (max 4 MB, 2 minutes)

### Backend
- **FastAPI**: Python web framework for REST API and WebSocket server
- **SQLite**: Lightweight database for users, chats, and messages
- **SQLAlchemy Core**: Database query interface
- **httpx**: Async HTTP client for Modal service communication

### Infrastructure
- **Modal**: GPU-backed Whisper large-v2 transcription service
- **Caddy**: Reverse proxy and TLS termination
- **No AWS**: All AWS dependencies removed

## Project Structure

```
.
├── app.py                      # FastAPI backend server
├── index.html                  # Landing page (homepage)
├── chat.html                   # Chat application page
├── main.css                    # Frontend styles
├── js/
│   ├── login.js               # Login and registration logic
│   └── chat.js                # Chat functionality and WebSocket
├── modal/
│   ├── modal_app.py           # Modal application with GPU Whisper service
│   ├── whisper_service.py     # Whisper transcription service
│   └── requirements_modal.txt # Modal service dependencies
├── schema.sql                  # Database schema
├── Caddyfile                   # Caddy web server configuration
├── requirements.txt            # FastAPI backend dependencies
├── .env.template               # Environment variables template
└── README.md                   # This file
```

## Setup

### Prerequisites

- Python 3.11+
- Modal account (for GPU transcription service)
- SQLite 3
- Caddy (for reverse proxy and TLS)

### Environment Variables

1. Copy the template:
   ```bash
   cp .env.template fastapi.env
   ```

2. Edit `fastapi.env` with your values:
   ```env
   SHARED_SECRET=<your-strong-secret>
   MODAL_SHARED_SECRET=<your-modal-shared-secret>
   MODAL_URL=<your-modal-endpoint-url>
   DATABASE_PATH=db/app.db
   ADMIN_USERNAME=admin
   ```

### Modal Service Setup

1. Install Modal CLI:
   ```bash
   pip install modal
   ```

2. Authenticate with Modal:
   ```bash
   modal token new
   ```

3. Create Modal secret with `MODAL_SHARED_SECRET`:
   ```bash
   modal secret create stt-secrets MODAL_SHARED_SECRET=<your-secret>
   ```

4. Deploy Modal app:
   ```bash
   cd modal
   modal deploy modal_app.py
   ```

5. Get your Modal endpoint URL (will be shown after deployment) and update `MODAL_URL` in `fastapi.env`

### Database Setup

1. Create database from schema:
   ```bash
   sqlite3 db/app.db < schema.sql
   ```

2. Create admin user (if needed):
   ```bash
   sqlite3 db/app.db
   INSERT INTO users (username, password_hash) VALUES ('admin', '<bcrypt-hash>');
   ```

### Running the Application

1. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Start FastAPI server:
   ```bash
   uvicorn app:app --host 0.0.0.0 --port 8000
   ```

3. Configure Caddy to reverse proxy to FastAPI (see `Caddyfile`)

4. Access the application:
   - Homepage: `http://localhost/` or `https://yourdomain.com/`
   - Chat: `http://localhost/chat.html` or `https://yourdomain.com/chat.html`

## API Endpoints

### Authentication
- `POST /api/login` - User login
- `POST /api/logout` - User logout
- `POST /api/register` - User registration (requires invite code)
- `GET /api/me` - Get current user info
- `GET /api/validate-invite` - Validate invitation code

### Chat
- `GET /api/chats` - Get all chats for current user
- `GET /api/get-messages` - Get messages for a chat (with pagination)
- `POST /api/send-message` - Send a text message
- `POST /api/mark-read` - Mark a chat as read

### Speech-to-Text
- `POST /api/stt` - Upload audio for transcription
  - Accepts: `multipart/form-data` with `audio` file and optional `chat_id`
  - Returns: Transcription result
  - Broadcasts: Transcription via WebSocket to chat participants

### Modal Warmup
- `POST /api/modal-warmup` - Trigger Modal model warmup (called automatically on login)

### WebSocket
- `WS /ws` - WebSocket connection for real-time messaging
  - Authentication: Send `{"type": "auth", "token": "<session_token>"}` on connect
  - Receives: `{"type": "transcription"|"message", ...}` messages

## Modal Service

The Modal service provides GPU-backed Whisper large-v2 transcription:

### Endpoints

1. **POST /warmup**
   - Headers: `x-modal-secret: <shared-secret>`
   - Purpose: Preload model to avoid cold-start latency
   - Returns: `{"status": "warmed"}`

2. **POST /transcribe**
   - Headers: `x-modal-secret: <shared-secret>`
   - Body: Raw audio bytes (webm, opus, mp3, wav, etc.)
   - Returns: `{"text": "...", "timestamp": "<ISO8601>"}`

### Configuration

- **GPU**: A10G (for Whisper large-v2)
- **Container Idle Timeout**: 5 minutes (keeps model warm)
- **Model**: OpenAI Whisper large-v2
- **Audio Support**: webm, opus, mp3, wav (via ffmpeg)

## Database Schema

The database uses SQLite with the following tables:

- **users**: User accounts with hashed passwords
- **registration_invitations**: Invite codes for user registration
- **chats**: Chat conversations (currently all one-on-one)
- **chat_participants**: Many-to-many relationship between users and chats
- **messages**: Chat messages with timestamps
- **sessions**: User authentication sessions with expiration
- **chat_reads**: Track when users last viewed each chat

See `schema.sql` for the complete schema with indexes and constraints.

## Security Features

- **Server-side Authorization**: All security checks enforced on backend
- **Password Hashing**: bcrypt with secure defaults
- **Session Management**: Token-based authentication with expiration (30 days)
- **Session Expiration Enforcement**: Server-side validation of `expires_at`
- **Invite-Only Registration**: Prevents unauthorized signups
- **Input Validation**: Username and message length constraints
- **SQL Injection Protection**: Parameterized queries throughout
- **Shared Secret Authentication**: Modal service protected by shared secret

## Performance Optimizations

- **Database Indexes**: Comprehensive indexes for common query patterns
- **WebSocket Keepalive**: Prevents connection timeouts
- **Infinite Scroll**: Efficient message pagination
- **Modal Warmup**: Model preloaded on login to avoid cold starts
- **GPU Acceleration**: Whisper large-v2 runs on Modal's GPU infrastructure
- **Container Warmup**: Modal containers stay warm for 5 minutes

## Audio Upload

- **Max File Size**: 4 MB (configurable via `MAX_AUDIO_SIZE` env var)
  - This limit is appropriate for 2-minute recordings: WebM/Opus typically produces 960 KB - 2 MB files
  - 4 MB provides ample headroom while preventing resource abuse
- **Client-side Validation**: File size checked before upload
- **Supported Formats**: webm, opus, mp3, wav (decoded via ffmpeg)
- **Recording Limit**: 2 minutes (120 seconds) maximum recording time

## Frontend Usage

### Homepage (`index.html`)
- Landing page with branding
- "Try V2 Chat" link to `/chat.html`

### Chat Application (`chat.html`)
- Login modal (if not authenticated)
- Chat interface (if authenticated)
- Admin: Chat selector for multiple conversations
- Regular users: Single chat with admin
- Real-time message updates via WebSocket
- Voice recording with transcription

## Maintenance

### Session Cleanup

Run periodically to remove expired sessions:

```bash
sqlite3 db/app.db "DELETE FROM sessions WHERE expires_at < datetime('now');"
```

Or set up a cron job:

```bash
0 2 * * * sqlite3 /path/to/db/app.db "DELETE FROM sessions WHERE expires_at < datetime('now');"
```

## Technical Implementation Notes

The following technical details may be relevant for developers extending or maintaining this application:

- **Chat Architecture**: All conversations are structured as one-on-one chats between regular users and the administrator
- **Transcription Service**: Speech-to-text functionality utilizes GPU-accelerated Whisper large-v2 model hosted on Modal infrastructure
- **Frontend Framework**: The application uses vanilla JavaScript without external frameworks for minimal dependencies and maximum performance
- **Audio Processing**: The Modal service automatically handles audio format conversion and decoding via ffmpeg, supporting multiple input formats
- **Transcription Model**: Transcription operations are synchronous; the client request blocks until transcription completes and results are returned
- **Real-time Communication**: WebSocket connections enable real-time broadcasting of transcriptions to all participants in a chat session

## Migration from Version 1

Version 2 represents a significant architectural refactoring that eliminates AWS dependencies
and introduces a more streamlined, performant infrastructure. The following changes have been
implemented:

### Removed Components (AWS Dependencies)
- AWS Lambda functions (replaced with Modal GPU service)
- AWS S3 storage (audio files now sent directly to FastAPI)
- boto3 library (removed from Python dependencies)
- `/api/get-presigned-url` endpoint (no longer required)
- `/api/get-transcription*` endpoints (replaced with synchronous endpoint)
- `/transcription-callback` endpoint (eliminated callback complexity)

### New Components (Version 2)
- Modal GPU service for high-performance transcription
- `/api/stt` endpoint for direct synchronous audio upload and transcription
- `/api/modal-warmup` endpoint for proactive model initialization
- Two-page frontend architecture (landing page and chat application)
- Modular JavaScript architecture (separated login and chat functionality)

## License

© 2025 Thomas Betz — MIT License
