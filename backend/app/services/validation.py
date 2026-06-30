from typing import Tuple, List
from backend.app.exceptions.custom_exceptions import ValidationError

class ValidationService:
    """Service governing strict input verification constraints and file validations."""

    def validate_project_input(
        self, title: str, script: str, duration: float, aspect_ratio: str
    ) -> Tuple[bool, str]:
        """Validates project title, script length, and duration parameters."""
        if not title.strip() or len(title) > 100:
            return False, "Title must be between 1 and 100 characters."
            
        if not script.strip() or len(script) > 5000:
            return False, "Script length must be between 1 and 5000 characters."
            
        if duration < 5.0 or duration > 180.0:
            return False, "Duration must be between 5 and 180 seconds."
            
        if aspect_ratio not in ["9:16", "16:9", "1:1"]:
            return False, "Aspect ratio must be '9:16', '16:9', or '1:1'."
            
        return True, ""

    def validate_uploaded_file(self, file_size_bytes: int, mime_type: str) -> None:
        """Enforces limits on user file uploads, validating formats and sizes.

        Raises:
            ValidationError: If file exceeds size limit or uses invalid format.
        """
        # Maximum upload size limit: 50MB
        MAX_SIZE = 50 * 1024 * 1024
        ALLOWED_MIMES = [
            "audio/mpeg", 
            "audio/mp3",
            "audio/wav", 
            "audio/x-wav",
            "image/png", 
            "image/jpeg", 
            "image/jpg",
            "font/ttf",
            "font/sfnt"
        ]

        if file_size_bytes > MAX_SIZE:
            raise ValidationError(f"File size exceeds maximum limit of {MAX_SIZE // (1024*1024)}MB.")

        if mime_type.lower() not in ALLOWED_MIMES:
            raise ValidationError(f"MIME type '{mime_type}' is not supported.")

    def validate_prompt_length(self, prompt: str) -> None:
        """Validates AI prompts string length boundaries."""
        if len(prompt) > 2000:
            raise ValidationError("Prompt text exceeds maximum limit of 2000 characters.")
        if not prompt.strip():
            raise ValidationError("Prompt text cannot be empty.")
