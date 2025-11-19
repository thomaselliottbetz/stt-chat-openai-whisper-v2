"""
FastAPI Backend Server for Speech-to-Text Chat Application

This module implements the complete backend infrastructure for a real-time chat application
with GPU-accelerated speech-to-text transcription. The application provides:

- User authentication and session management with server-side expiration enforcement
- Invite-only user registration system
- Real-time bidirectional messaging via WebSocket connections
- Speech-to-text transcription via Modal GPU service (Whisper large-v2)
- Chat management with read status tracking
- Admin interface for managing multiple conversations

Architecture:
    - FastAPI framework for REST API and WebSocket endpoints
    - SQLite database with SQLAlchemy Core for data persistence
    - In-memory session cache for performance optimization
    - Modal service integration for GPU-backed transcription
    - WebSocket broadcasting for real-time message delivery

Security:
    - All authentication enforced server-side
    - Password hashing via bcrypt
    - Session tokens with expiration (30 days)
    - Parameterized SQL queries to prevent injection
    - Shared secret authentication for Modal service

Author: Thomas Betz
License: MIT
"""
import sqlite3
import os
import uuid
import asyncio
import json
import secrets
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    WebSocket,
    Response,
    Cookie,
    Form,
    Depends,
    Body,
    Query,
    UploadFile,
    File,
)
from fastapi.responses import JSONResponse
from passlib.hash import bcrypt
from sqlalchemy import create_engine, text

# Load environment variables from fastapi.env file
# This file must be created from .env.template and configured with actual values
load_dotenv("fastapi.env")

# ============================================================================
# Configuration Management
# ============================================================================
# All sensitive configuration is loaded from environment variables to ensure
# security and flexibility across different deployment environments.

# Database configuration
# Path to SQLite database file (absolute or relative to application root)
DATABASE_PATH = os.getenv("DATABASE_PATH", "db/app.db")

# Internal API authentication secret
# Used for securing internal API communications
# Must be a strong, randomly generated value
SHARED_SECRET = os.getenv("SHARED_SECRET")
if not SHARED_SECRET:
    raise ValueError(
        "SHARED_SECRET environment variable must be set. "
        "Generate a secure secret using: python3 -c \"import secrets; print(secrets.token_urlsafe(32))\""
    )

# Modal service configuration
# These values are required for communication with the Modal GPU transcription service
MODAL_URL = os.getenv("MODAL_URL")
if not MODAL_URL or MODAL_URL == "$MODAL_URL":
    raise ValueError(
        "MODAL_URL environment variable must be set with the actual Modal endpoint URL. "
        "Obtain this URL after deploying the Modal application."
    )

MODAL_SHARED_SECRET = os.getenv("MODAL_SHARED_SECRET")
if not MODAL_SHARED_SECRET or MODAL_SHARED_SECRET == "$MODAL_SHARED_SECRET":
    raise ValueError(
        "MODAL_SHARED_SECRET environment variable must be set with the actual shared secret. "
        "This must match the secret configured in Modal: modal secret create stt-secrets MODAL_SHARED_SECRET=<secret>"
    )

# Maximum audio file size for uploads (default: 4 MB)
# This limit prevents excessive resource consumption and ensures reasonable processing times
# For 2-minute recordings, WebM/Opus typically produces files of 960 KB - 2 MB depending on bitrate,
# so 4 MB provides ample headroom while preventing abuse
MAX_AUDIO_SIZE = int(os.getenv("MAX_AUDIO_SIZE", 4 * 1024 * 1024))

# Administrator username
# Users with this username receive special privileges (e.g., chat selector interface)
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")


# ============================================================================
# Utility Functions
# ============================================================================

def generate_token() -> str:
    """
    Generate a cryptographically secure random token for session management.
    
    Returns:
        str: A URL-safe base64-encoded token (32 bytes of randomness)
    """
    return secrets.token_urlsafe(32)


def get_username_by_id(user_id: int) -> str:
    """
    Retrieve username by user ID from the database.
    
    Args:
        user_id: The unique identifier for the user
        
    Returns:
        str: The username associated with the user_id, or "unknown" if not found
    """
    db = get_db()
    cur = db.execute("SELECT username FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    db.close()
    if row:
        return row[0]
    return "unknown"


def get_db() -> sqlite3.Connection:
    """
    Create and return a database connection with row factory configured.
    
    The row factory is set to sqlite3.Row to enable dictionary-like access
    to query results (e.g., row['column_name']).
    
    Returns:
        sqlite3.Connection: A configured database connection
        
    Note:
        Callers are responsible for closing the connection when finished.
    """
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password: str) -> str:
    """
    Hash a plaintext password using bcrypt.
    
    Args:
        password: The plaintext password to hash
        
    Returns:
        str: The bcrypt hash of the password
        
    Note:
        bcrypt automatically handles salt generation and includes it in the hash.
    """
    return bcrypt.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """
    Verify a plaintext password against a bcrypt hash.
    
    Args:
        password: The plaintext password to verify
        hashed: The bcrypt hash to compare against
        
    Returns:
        bool: True if the password matches the hash, False otherwise
    """
    return bcrypt.verify(password, hashed)


# ============================================================================
# Application Initialization
# ============================================================================

# FastAPI application instance
app = FastAPI(
    title="Speech-to-Text Chat API",
    description="REST API and WebSocket server for real-time chat with speech-to-text transcription",
    version="2.0.0"
)

# WebSocket connection registry
# Maps username -> WebSocket connection for real-time message broadcasting
connections: dict[str, WebSocket] = {}

# In-memory session cache for performance optimization
# Maps session_token -> user_id for fast authentication lookups
# This cache is validated against the database on each request
app.state.sessions: dict[str, int] = {}

# ============================================================================
# Timezone Configuration
# ============================================================================

# Pacific timezone for timestamp formatting in user-facing messages
PACIFIC = ZoneInfo("America/Los_Angeles")


def format_pacific(ts: str) -> str:
    """
    Convert a timestamp string to a human-readable format in Pacific timezone.
    
    This function handles multiple timestamp formats commonly used in the application:
    - ISO8601 format (e.g., "2024-01-15T14:30:00+00:00")
    - SQLite datetime format (e.g., "2024-01-15 14:30:00")
    
    The output format is: "Day, Mon D, HH:MM" (e.g., "Mon, Jan 15, 14:30")
    
    Args:
        ts: Timestamp string in ISO8601 or SQLite datetime format
        
    Returns:
        str: Formatted timestamp string in Pacific timezone, or original string if parsing fails
    """
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)  # assume UTC if naive
    except Exception:
        try:
            # SQLite default CURRENT_TIMESTAMP: 'YYYY-MM-DD HH:MM:SS' (UTC)
            dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except Exception:
            return ts  # fallback: return as-is

    dt_pacific = dt.astimezone(PACIFIC)
    return dt_pacific.strftime("%a, %b %-d, %H:%M")


# ============================================================================
# Authentication and Authorization
# ============================================================================

async def get_current_user(request: Request) -> int:
    """
    FastAPI dependency function for authenticating requests via session token.
    
    This function implements a two-tier authentication system:
    1. In-memory cache lookup for performance (app.state.sessions)
    2. Database validation to ensure session is still valid and not expired
    
    The function enforces server-side session expiration by checking the
    expires_at timestamp in the database. Expired sessions are automatically
    deleted from both the database and in-memory cache.
    
    Args:
        request: FastAPI Request object containing cookies
        
    Returns:
        int: The user_id associated with the valid session token
        
    Raises:
        HTTPException (401): If no token provided, token is invalid, or session is expired
        
    Security Notes:
        - Session expiration is enforced server-side, not client-side
        - Expired sessions are immediately deleted to prevent reuse
        - Both database and cache are checked to ensure consistency
    """
    token = request.cookies.get("session_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    # Performance optimization: check in-memory cache first
    # This avoids database queries for active sessions
    user_id = app.state.sessions.get(token)
    if user_id:
        # Verify session hasn't expired in DB
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "SELECT user_id, expires_at FROM sessions WHERE token = ?",
            (token,)
        )
        row = cur.fetchone()
        conn.close()
        
        if not row:
            # Session not in DB, remove from memory
            app.state.sessions.pop(token, None)
            raise HTTPException(status_code=401, detail="Invalid session")
        
        # Check expiration
        expires_at = datetime.fromisoformat(row[1]) if isinstance(row[1], str) else row[1]
        if expires_at < datetime.now(timezone.utc):
            # Session expired - delete from DB and memory
            app.state.sessions.pop(token, None)
            conn = get_db()
            cur = conn.cursor()
            cur.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
            conn.close()
            raise HTTPException(status_code=401, detail="Session expired")
        
        return user_id
    
    # Not in memory, check DB
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, expires_at FROM sessions WHERE token = ?",
        (token,)
    )
    row = cur.fetchone()
    
    if not row:
        conn.close()
        raise HTTPException(status_code=401, detail="Invalid session")
    
    # Check expiration
    expires_at = datetime.fromisoformat(row[1]) if isinstance(row[1], str) else row[1]
    if expires_at < datetime.now(timezone.utc):
        # Session expired - delete from DB
        cur.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        conn.close()
        raise HTTPException(status_code=401, detail="Session expired")
    
    conn.close()
    
    # Add to memory cache
    user_id = row[0]
    app.state.sessions[token] = user_id
    return user_id


@app.post("/api/stt")
async def stt_endpoint(
    audio: UploadFile = File(...),
    chat_id: Optional[str] = Form(None),
    user_id: int = Depends(get_current_user),
):
    """
    Synchronous STT endpoint that:
    1. Accepts audio blob upload from browser
    2. Forwards audio bytes to Modal STT service
    3. Receives transcription synchronously
    4. Broadcasts transcription via WebSocket to correct chat
    5. Saves message to DB exactly like previous callback did
    """
    username = get_username_by_id(user_id)
    
    # Enforce max audio size
    audio_bytes = await audio.read()
    if len(audio_bytes) > MAX_AUDIO_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"Audio file too large. Maximum size: {MAX_AUDIO_SIZE / (1024 * 1024):.1f} MB"
        )
    
    # Parse chat_id from form data (optional)
    parsed_chat_id = None
    if chat_id:
        try:
            parsed_chat_id = int(chat_id)
        except (ValueError, TypeError):
            pass
    
    # Determine chat_id (admin can specify, regular users use their chat with admin)
    if username == ADMIN_USERNAME and parsed_chat_id:
        target_chat_id = parsed_chat_id
    else:
        # Regular users: get or create chat with admin
        sender_id = user_id
        admin_id = get_user_id_by_username(ADMIN_USERNAME)
        if admin_id is None:
            raise HTTPException(status_code=500, detail="Admin user not found")
        target_chat_id = get_or_create_chat(sender_id, admin_id)
    
    # Forward audio to Modal STT service
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            # Modal endpoint expects audio bytes in request body
            response = await client.post(
                f"{MODAL_URL}/transcribe",
                content=audio_bytes,
                headers={
                    "x-modal-secret": MODAL_SHARED_SECRET,
                    "Content-Type": audio.content_type or "audio/webm",
                },
            )
            response.raise_for_status()
            result = response.json()
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Modal service error: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"STT processing error: {str(e)}")
    
    transcription_text = result.get("text", "").strip()
    if not transcription_text:
        raise HTTPException(status_code=400, detail="Empty transcription")
    
    # Save transcription to DB using the determined chat_id
    ts_iso = datetime.now(PACIFIC).isoformat(timespec="seconds")
    try:
        sender_id = user_id
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO messages (chat_id, sender_id, text, timestamp)
                    VALUES (:cid, :sid, :text, :timestamp)
                    """
                ),
                {
                    "cid": target_chat_id,
                    "sid": sender_id,
                    "text": transcription_text.strip(),
                    "timestamp": ts_iso,
                },
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save message: {str(e)}")
    
    # Broadcast via WebSocket (same payload shape as before)
    payload = {
        "type": "transcription",
        "chat_id": target_chat_id,
        "text": transcription_text,
        "sender": username,
        "timestamp": format_pacific(ts_iso),
    }
    
    # Send to admin if not admin themselves
    if username != ADMIN_USERNAME:
        admin_ws = connections.get(ADMIN_USERNAME)
        if admin_ws:
            try:
                await admin_ws.send_text(json.dumps(payload))
            except Exception:
                connections.pop(ADMIN_USERNAME, None)
    
    # Send to sender
    sender_ws = connections.get(username)
    if sender_ws:
        try:
            await sender_ws.send_text(json.dumps(payload))
        except Exception:
            connections.pop(username, None)
    
    # Send to other chat participants
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT u.username
                    FROM chat_participants cp
                    JOIN users u ON u.id = cp.user_id
                    WHERE cp.chat_id = :cid
                """
                ),
                {"cid": target_chat_id},
            ).fetchall()

        partners = [
            p[0]
            for p in rows
            if p[0] not in (username, ADMIN_USERNAME)
        ]

        for partner in partners:
            partner_ws = connections.get(partner)
            if partner_ws:
                try:
                    await partner_ws.send_text(json.dumps(payload))
                except Exception:
                    connections.pop(partner, None)
    except Exception:
        pass
    
    return {"status": "ok", "transcription": transcription_text}


@app.post("/api/modal-warmup")
async def modal_warmup(user_id: int = Depends(get_current_user)):
    """
    Warmup endpoint that triggers Modal model preloading to avoid cold-start latency.
    Called on user login.
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{MODAL_URL}/warmup",
                headers={"x-modal-secret": MODAL_SHARED_SECRET},
            )
            response.raise_for_status()
    except Exception as e:
        # Don't fail login if warmup fails, just log it
        print(f"Modal warmup failed: {e}")
    
    return {"status": "ok"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    username = None

    try:
        # Wait for the client to send the auth message
        try:
            auth_message = await asyncio.wait_for(websocket.receive_text(), timeout=10)
        except asyncio.TimeoutError:
            await websocket.close(code=1008)
            return

        data = json.loads(auth_message)

        if data.get("type") != "auth":
            await websocket.close(code=1008)
            return

        token = data.get("token")
        if not token or token not in app.state.sessions:
            await websocket.close(code=1008)
            return

        user_id = app.state.sessions[token]
        username = get_username_by_id(user_id)

        # Replace old connection if user reconnects
        if username in connections:
            try:
                old_ws = connections[username]
                await old_ws.close(code=1000)
            except Exception:
                pass

        connections[username] = websocket

        # Keep the connection alive
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                try:
                    await websocket.send_text(json.dumps({"type": "ping"}))
                except Exception:
                    break

    except Exception:
        pass
    finally:
        if username:
            connections.pop(username, None)


@app.post("/api/register")
async def register(
    username: str = Form(...), password: str = Form(...), invite_code: str = Form(...)
):
    db = get_db()

    # Validate invite code
    cur = db.execute(
        "SELECT id, used FROM registration_invitations WHERE code = ?", (invite_code,)
    )
    invite = cur.fetchone()
    if not invite:
        raise HTTPException(status_code=400, detail="Invalid invite code")
    if invite["used"]:
        raise HTTPException(status_code=400, detail="Invite code already used")

    # Create user
    try:
        password_hash = hash_password(password)
        db.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash),
        )
        db.execute(
            "UPDATE registration_invitations SET used = 1 WHERE id = ?", (invite["id"],)
        )
        db.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Username already exists")

    return {"status": "registered"}


@app.post("/api/login")
async def login(username: str = Form(...), password: str = Form(...)):
    conn = sqlite3.connect(DATABASE_PATH)
    cur = conn.cursor()

    # Check credentials
    cur.execute(
        "SELECT id, username, password_hash FROM users WHERE username = ?", (username,)
    )
    row = cur.fetchone()

    if not row or not verify_password(password, row[2]):
        conn.close()
        raise HTTPException(status_code=401, detail="Invalid credentials")

    user_id, uname = row[0], row[1]
    token = generate_token()

    # Insert session
    cur.execute("INSERT INTO sessions (user_id, token) VALUES (?, ?)", (user_id, token))
    conn.commit()
    conn.close()

    # Ensure session is in memory
    if not hasattr(app.state, "sessions"):
        app.state.sessions = {}
    app.state.sessions[token] = user_id

    # Trigger Modal warmup (non-blocking, don't fail login if it fails)
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            await client.post(
                f"{MODAL_URL}/warmup",
                headers={"x-modal-secret": MODAL_SHARED_SECRET},
            )
    except Exception:
        # Warmup failure shouldn't block login
        pass

    redirect_url = "/chat.html"
    response = JSONResponse(content={"status": "logged_in", "redirect": redirect_url})
    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=30 * 24 * 60 * 60,
    )
    return response


@app.get("/api/me")
async def me(request: Request):
    token = request.cookies.get("session_token")
    if not token or token not in app.state.sessions:
        raise HTTPException(status_code=401, detail="Unauthorized")

    user_id = app.state.sessions[token]
    username = get_username_by_id(user_id)
    return {
        "username": username,
        "token": token,
        "isAdmin": username == ADMIN_USERNAME,
    }


@app.post("/api/logout")
async def logout(response: Response, request: Request):
    token = request.cookies.get("session_token")
    if token and token in app.state.sessions:
        del app.state.sessions[token]
    response.delete_cookie("session_token")
    return {"status": "logged_out"}


@app.get("/api/validate-invite")
async def validate_invite(code: str):
    db = get_db()
    cur = db.execute(
        "SELECT id, used FROM registration_invitations WHERE code = ?", (code,)
    )
    invite = cur.fetchone()
    db.close()
    if not invite:
        raise HTTPException(status_code=400, detail="Invalid invite code")
    if invite["used"]:
        raise HTTPException(status_code=400, detail="Invite code already used")
    return {"status": "valid"}


engine = create_engine(
    f"sqlite:///{DATABASE_PATH}", connect_args={"check_same_thread": False}
)


def get_user_id_by_username(username):
    with engine.connect() as conn:
        result = conn.execute(
            text("SELECT id FROM users WHERE username = :u"), {"u": username}
        ).fetchone()
        return result[0] if result else None


def get_or_create_chat(user1_id, user2_id):
    with engine.begin() as conn:
        result = conn.execute(
            text(
                """
            SELECT c.id FROM chats c
            JOIN chat_participants cp1 ON cp1.chat_id = c.id AND cp1.user_id = :u1
            JOIN chat_participants cp2 ON cp2.chat_id = c.id AND cp2.user_id = :u2
        """
            ),
            {"u1": user1_id, "u2": user2_id},
        ).fetchone()
        if result:
            return result[0]
        chat_id = conn.execute(text("INSERT INTO chats DEFAULT VALUES")).lastrowid
        conn.execute(
            text(
                "INSERT INTO chat_participants (chat_id, user_id) VALUES (:c, :u1), (:c, :u2)"
            ),
            {"c": chat_id, "u1": user1_id, "u2": user2_id},
        )
        return chat_id


def save_transcribed_message(sender_username: str, message_text: str, timestamp: str):
    sender_id = get_user_id_by_username(sender_username)
    if sender_id is None:
        raise Exception(f"Unknown sender: {sender_username}")

    admin_id = get_user_id_by_username(ADMIN_USERNAME)
    if admin_id is None:
        raise Exception(f"Admin user '{ADMIN_USERNAME}' not found")

    chat_id = get_or_create_chat(sender_id, admin_id)

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO messages (chat_id, sender_id, text, timestamp)
                VALUES (:cid, :sid, :text, :timestamp)
                """
            ),
            {
                "cid": chat_id,
                "sid": sender_id,
                "text": message_text.strip(),
                "timestamp": timestamp,
            },
        )


@app.get("/api/chats")
def get_chats(session_token: str = Cookie(None)):
    """
    Get all chats for the authenticated user.
    SECURITY: Regular (non-admin) users can ONLY see their chat with admin.
    Admin can see all their chats with other users.
    This is enforced server-side regardless of client-side manipulation.
    """
    user = validate_session(session_token)
    username = user["username"]
    user_id = get_user_id_by_username(username)
    
    # SECURITY: Regular users should ONLY see their chat with admin
    # Admin can see all their chats
    is_admin_user = username == ADMIN_USERNAME
    
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT 
                    c.id,
                    u.username,
                    m.text AS last_message,
                    m.timestamp,
                    (
                        SELECT COUNT(*) FROM messages msg
                        WHERE msg.chat_id = c.id
                        AND msg.sender_id != :me
                        AND msg.timestamp > IFNULL(
                            (SELECT MAX(viewed_at) FROM chat_reads cr
                             WHERE cr.chat_id = c.id AND cr.user_id = :me), 
                            0
                        )
                    ) AS unread_count
                FROM chats c
                JOIN chat_participants cp ON cp.chat_id = c.id
                JOIN chat_participants cp2 ON cp2.chat_id = c.id
                JOIN users u ON u.id = cp2.user_id
                LEFT JOIN (
                    SELECT chat_id, text, MAX(timestamp) as timestamp
                    FROM messages
                    GROUP BY chat_id
                ) m ON m.chat_id = c.id
                WHERE cp.user_id = :me AND u.id != :me
                ORDER BY m.timestamp DESC NULLS LAST
                """
            ),
            {"me": user_id},
        ).fetchall()

        # SECURITY: Additional server-side filtering
        # Regular users can ONLY have their chat with admin
        admin_id = get_user_id_by_username(ADMIN_USERNAME)
        filtered_rows = []
        
        for r in rows:
            chat_id = r[0]
            other_username = r[1]
            
            # For regular users, only return chats where the other participant is admin
            if not is_admin_user:
                if other_username != ADMIN_USERNAME:
                    continue
            
            filtered_rows.append(r)

        return [
            {
                "chat_id": r[0],
                "username": r[1],
                "last_message": r[2],
                "timestamp": format_pacific(r[3]) if r[3] else None,
                "unread": r[4] > 0,
            }
            for r in filtered_rows
        ]


@app.get("/api/get-messages")
def get_messages(
    chat_id: int,
    before_id: int = Query(None),
    session_token: str = Cookie(None),
):
    """
    Get messages for a specific chat.
    SECURITY: Verifies the user is a participant AND for regular users,
    ensures they can ONLY access their chat with admin.
    """
    user = validate_session(session_token)
    username = user["username"]
    user_id = get_user_id_by_username(username)
    is_admin_user = username == ADMIN_USERNAME

    with engine.connect() as conn:
        # Verify user is a participant - THIS IS THE SECURITY CHECK
        check = conn.execute(
            text(
                "SELECT 1 FROM chat_participants WHERE chat_id = :cid AND user_id = :uid"
            ),
            {"cid": chat_id, "uid": user_id},
        ).fetchone()
        if not check:
            raise HTTPException(status_code=403, detail="Not in chat")
        
        # ADDITIONAL SECURITY: Regular users can ONLY access chats with admin
        if not is_admin_user:
            # Get all participants in this chat
            participants = conn.execute(
                text(
                    """
                    SELECT u.username FROM chat_participants cp
                    JOIN users u ON u.id = cp.user_id
                    WHERE cp.chat_id = :cid
                    """
                ),
                {"cid": chat_id},
            ).fetchall()
            
            participant_usernames = [p[0] for p in participants]
            
            # Regular users can ONLY be in chats with admin
            if ADMIN_USERNAME not in participant_usernames:
                raise HTTPException(
                    status_code=403,
                    detail="Access denied: regular users can only access chats with admin",
                )

            # Ensure there are only 2 participants (user and admin)
            if len(participant_usernames) != 2:
                raise HTTPException(
                    status_code=403, detail="Access denied: invalid chat configuration"
                )

        if before_id:
            # Fetch older messages in ascending order
            query = """
            SELECT m.id, u.username, m.text, m.timestamp
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE m.chat_id = :cid AND m.id < :before_id
            ORDER BY m.id DESC
            LIMIT 10
            """
            rows = conn.execute(
                text(query), {"cid": chat_id, "before_id": before_id}
            ).fetchall()
            rows = list(rows)[::-1] # flip to ascending
        else:
            # Initial load: latest 10, then reverse
            query = """
            SELECT m.id, u.username, m.text, m.timestamp
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE m.chat_id = :cid
            ORDER BY m.id DESC
            LIMIT 10
            """
            rows = conn.execute(text(query), {"cid": chat_id}).fetchall()
            rows = list(rows)[::-1]  # flip to ascending

        return [
            {
                "id": r[0],
                "sender": r[1],
                "text": r[2],
                "timestamp": format_pacific(r[3]),
            }
            for r in rows
        ]


@app.post("/api/send-message")
async def send_message(data: dict, session_token: str = Cookie(None)):
    """
    Send a message to a chat.
    SECURITY: Verifies the user is a participant AND for regular users,
    ensures they can ONLY send messages to their chat with admin.
    """
    user = validate_session(session_token)
    username = user["username"]
    user_id = get_user_id_by_username(username)
    is_admin_user = username == ADMIN_USERNAME
    chat_id = data.get("chat_id")
    text_msg = data.get("text")
    if not chat_id or not text_msg:
        raise HTTPException(status_code=400, detail="Missing chat_id or text")

    now_iso = datetime.now(PACIFIC).isoformat(timespec="seconds")  # store ISO
    with engine.begin() as conn:
        # Security check: verify user is a participant
        check = conn.execute(
            text(
                """
            SELECT 1 FROM chat_participants WHERE chat_id = :cid AND user_id = :uid
        """
            ),
            {"cid": chat_id, "uid": user_id},
        ).fetchone()
        if not check:
            raise HTTPException(status_code=403, detail="Not in chat")
        
        # ADDITIONAL SECURITY: Regular users can ONLY send messages to chats with admin
        if not is_admin_user:
            participants = conn.execute(
                text(
                    """
                    SELECT u.username FROM chat_participants cp
                    JOIN users u ON u.id = cp.user_id
                    WHERE cp.chat_id = :cid
                    """
                ),
                {"cid": chat_id},
            ).fetchall()
            
            participant_usernames = [p[0] for p in participants]
            
            # Regular users can ONLY send to chats with admin
            if ADMIN_USERNAME not in participant_usernames:
                raise HTTPException(
                    status_code=403,
                    detail="Access denied: regular users can only message in chats with admin",
                )

            # Ensure there are only 2 participants (user and admin)
            if len(participant_usernames) != 2:
                raise HTTPException(
                    status_code=403, detail="Access denied: invalid chat configuration"
                )
        conn.execute(
            text(
                """
            INSERT INTO messages (chat_id, sender_id, text, timestamp)
            VALUES (:cid, :sid, :txt, :ts)
        """
            ),
            {"cid": chat_id, "sid": user_id, "txt": text_msg, "ts": now_iso},
        )

    # Determine recipient (chat partner)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT u.username FROM chat_participants cp
                JOIN users u ON u.id = cp.user_id
                WHERE cp.chat_id = :cid AND u.username != :me
            """
            ),
            {"cid": chat_id, "me": user["username"]},
        ).fetchall()

    # Send to chat partner(s) and self
    targets = [r[0] for r in rows] + [user["username"]]
    display_ts = format_pacific(now_iso)
    payload = {
        "type": "message",
        "chat_id": chat_id,
        "sender": user["username"],
        "text": text_msg,
        "timestamp": display_ts,
    }

    for username in targets:
        ws = connections.get(username)
        if ws:
            asyncio.create_task(ws.send_text(json.dumps(payload)))

    return {"status": "ok"}


def validate_session(session_token: str = Cookie(None)):
    if not session_token:
        raise HTTPException(status_code=401, detail="Missing session token")

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT u.id, u.username, s.expires_at FROM users u JOIN sessions s ON u.id = s.user_id WHERE s.token = ?",
        (session_token,),
    )
    row = cur.fetchone()

    if not row:
        conn.close()
        raise HTTPException(status_code=401, detail="Invalid session")
    
    # Check session expiration
    expires_at = datetime.fromisoformat(row[2]) if isinstance(row[2], str) else row[2]
    if expires_at < datetime.now(timezone.utc):
        # Session expired - delete from DB
        cur.execute("DELETE FROM sessions WHERE token = ?", (session_token,))
        conn.commit()
        conn.close()
        raise HTTPException(status_code=401, detail="Session expired")

    conn.close()
    return {"id": row[0], "username": row[1]}


@app.post("/api/mark-read")
def mark_chat_read(data: dict, session_token: str = Cookie(None)):
    user = validate_session(session_token)
    user_id = get_user_id_by_username(user["username"])
    chat_id = data.get("chat_id")

    if not chat_id:
        raise HTTPException(status_code=400, detail="Missing chat_id")

    now = datetime.now(PACIFIC).isoformat(timespec="seconds")
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO chat_reads (chat_id, user_id, viewed_at)
                VALUES (:cid, :uid, :ts)
                ON CONFLICT(chat_id, user_id) 
                DO UPDATE SET viewed_at = :ts
                """
            ),
            {"cid": chat_id, "uid": user_id, "ts": now},
        )
    return {"status": "ok"}


