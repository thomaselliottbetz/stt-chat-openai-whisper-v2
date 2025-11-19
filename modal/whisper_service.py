"""
Whisper Transcription Service Module

This module provides the core transcription functionality for the Modal GPU service.
It encapsulates the Whisper model loading and audio transcription logic, making it
reusable and testable within the Modal environment.

The module handles:
    - Lazy loading of the Whisper large-v2 model
    - Audio file processing via temporary files
    - Transcription execution with proper cleanup

Audio Format Support:
    The Whisper library, in conjunction with ffmpeg (installed in the Modal image),
    supports a wide variety of audio formats including:
    - WebM (with Opus codec)
    - MP3
    - WAV
    - OGG
    - And other formats supported by ffmpeg

Author: Thomas Betz
License: MIT
"""
import whisper
import tempfile
import os


# Global model instance (loaded at module import)
_model = None


def get_model():
    """
    Get or initialize the Whisper large-v2 model instance.
    
    This function implements lazy loading: the model is only loaded on first access.
    Subsequent calls return the cached model instance, avoiding redundant loading
    operations which are computationally expensive.
    
    Returns:
        whisper.Whisper: The loaded Whisper large-v2 model instance
        
    Note:
        Model loading occurs once per container lifecycle. The Modal container
        keeps the model in memory for the duration of its idle timeout period.
    """
    global _model
    if _model is None:
        _model = whisper.load_model("large-v2")
    return _model


def transcribe_audio_bytes(audio_bytes: bytes) -> dict:
    """
    Transcribe raw audio bytes to text using Whisper large-v2 model.
    
    This function processes audio data by:
    1. Writing the audio bytes to a temporary file
    2. Passing the file to Whisper for transcription
    3. Extracting and cleaning the transcribed text
    4. Cleaning up the temporary file
    
    The Whisper library automatically handles audio format decoding via ffmpeg,
    which is installed in the Modal container image.
    
    Args:
        audio_bytes: Raw audio file bytes in any format supported by ffmpeg
                    (e.g., WebM, Opus, MP3, WAV, OGG)
        
    Returns:
        dict: Transcription result dictionary containing:
            {
                "text": str  # The transcribed text, stripped of leading/trailing whitespace
            }
            
    Raises:
        Exception: If transcription fails (e.g., invalid audio format, corrupted data)
        
    Note:
        The temporary file is always cleaned up, even if transcription fails.
        This prevents disk space accumulation in long-running containers.
    """
    model = get_model()
    
    # Write audio bytes to temporary file
    # Whisper can handle webm/opus via ffmpeg
    with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name
    
    try:
        # Transcribe using Whisper (ffmpeg handles decoding)
        result = model.transcribe(tmp_path)
        return {"text": result["text"].strip()}
    finally:
        # Clean up temporary file
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
