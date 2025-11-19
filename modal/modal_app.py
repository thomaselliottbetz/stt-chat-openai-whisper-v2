"""
Modal GPU Service for Whisper large-v2 Speech-to-Text Transcription

This module implements a Modal-based GPU service that provides high-performance
speech-to-text transcription using OpenAI's Whisper large-v2 model. The service
is designed to be called synchronously from the FastAPI backend.

Architecture:
    - Modal App with GPU-enabled functions
    - WhisperModel class that loads the model at container startup
    - Web endpoints for warmup and transcription
    - Shared secret authentication for security

Features:
    - GPU acceleration via Modal's A10G instances
    - Automatic model loading on container startup
    - Container warmup to minimize cold-start latency
    - Support for multiple audio formats via ffmpeg
    - Synchronous transcription API

Security:
    - Shared secret authentication via x-modal-secret header
    - Secrets managed through Modal's secret management system

Author: Thomas Betz
License: MIT
"""
import os
from datetime import datetime, timezone
import modal

# Modal app configuration
app = modal.App("stt-whisper-v2")

# GPU configuration for Whisper large-v2
# ffmpeg is installed via apt_install for webm/opus decoding
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg")
    .pip_install("openai-whisper==20231117")
)

# Shared secret for authentication (set via Modal secrets)
# This is loaded from Modal Secret named "stt-secrets" at runtime
# The placeholder here is just for local development - production uses Modal secrets
MODAL_SHARED_SECRET = os.getenv("MODAL_SHARED_SECRET", "$MODAL_SHARED_SECRET")


@app.function(
    image=image,
    gpu=modal.gpu.A10G(),  # GPU for Whisper large-v2
    container_idle_timeout=300,  # Keep container warm for 5 minutes
    secrets=[modal.Secret.from_name("stt-secrets")],  # Contains MODAL_SHARED_SECRET
)
class WhisperModel:
    """Whisper model container that loads large-v2 at startup."""
    
    def __init__(self):
        """Initialize Whisper model on container startup."""
        import whisper
        self.model = whisper.load_model("large-v2")
    
    @modal.method()
    def transcribe(self, audio_bytes: bytes) -> dict:
        """
        Transcribe audio bytes using Whisper large-v2.
        
        Args:
            audio_bytes: Raw audio file bytes
            
        Returns:
            dict: Transcription result with 'text' field
        """
        # Use whisper_service module
        from whisper_service import transcribe_audio_bytes
        return transcribe_audio_bytes(audio_bytes)
    
    @modal.method()
    def warmup(self) -> dict:
        """
        Warmup method - touches model to ensure it's loaded.
        Can also transcribe 1-second silent audio if needed.
        
        Returns:
            dict: Status confirmation
        """
        # Model is already loaded in __init__, just verify it's accessible
        if self.model is None:
            import whisper
            self.model = whisper.load_model("large-v2")
        return {"status": "warmed"}


# Global model instance for endpoints
_whisper_model = None


def get_whisper_model():
    """Get or create WhisperModel instance."""
    global _whisper_model
    if _whisper_model is None:
        _whisper_model = WhisperModel()
    return _whisper_model


# Warmup route
@app.function(
    image=image,
    secrets=[modal.Secret.from_name("stt-secrets")],
)
@modal.web_endpoint(method="POST", label="warmup")
def warmup(x_modal_secret: str = modal.web.Header(alias="x-modal-secret")):
    """
    Warmup endpoint to preload model and avoid cold-start latency.
    
    POST /warmup
    Headers: x-modal-secret
    
    Returns:
        dict: {"status": "warmed"}
    """
    # Validate shared secret
    if x_modal_secret != MODAL_SHARED_SECRET:
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    # Trigger warmup
    model = get_whisper_model()
    result = model.warmup()
    
    return result


# Transcription route
@app.function(
    image=image,
    secrets=[modal.Secret.from_name("stt-secrets")],
)
@modal.web_endpoint(method="POST", label="transcribe")
def transcribe(
    audio: bytes = modal.web.Body(),
    x_modal_secret: str = modal.web.Header(alias="x-modal-secret")
):
    """
    Transcription endpoint for audio-to-text conversion.
    
    POST /transcribe
    Headers:
        x-modal-secret: <shared secret>
    Body:
        raw audio bytes (multipart form or binary)
    
    Returns:
        dict: {
            "text": <string>,
            "timestamp": <ISO8601>
        }
    Note: sender is not known on Modal side, FastAPI will insert it.
    """
    # Validate shared secret
    if x_modal_secret != MODAL_SHARED_SECRET:
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    if not audio:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Missing audio data")
    
    # Transcribe using Whisper service
    model = get_whisper_model()
    result = model.transcribe(audio)
    
    # Add timestamp (ISO8601 format)
    timestamp = datetime.now(timezone.utc).isoformat()
    
    return {
        "text": result["text"],
        "timestamp": timestamp
    }
