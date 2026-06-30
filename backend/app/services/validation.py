import re
from typing import Tuple

class ValidationService:
    """Service responsible for validating user inputs and asset file integrity.

    Responsibilities:
        - Sanitize and filter toxic text inputs.
        - Check aspect ratio formatting constraints.
        - Enforce duration boundaries.
    """

    def validate_project_input(
        self, title: str, script: str, duration: float, aspect_ratio: str
    ) -> Tuple[bool, str]:
        """Validates baseline metadata configurations for a project.

        Args:
            title: Title of video.
            script: Raw video narration script text.
            duration: Video segment length in seconds.
            aspect_ratio: Screen layout ratio format.

        Returns:
            A tuple of (is_valid: bool, error_message: str).
        """
        if not title.strip() or len(title) > 100:
            return False, "Title must be between 1 and 100 characters."
            
        if not script.strip() or len(script) > 5000:
            return False, "Script length must be between 1 and 5000 characters."
            
        if duration < 5.0 or duration > 180.0:
            return False, "Duration must be between 5 and 180 seconds."
            
        if aspect_ratio not in ["9:16", "16:9", "1:1"]:
            return False, "Aspect ratio must be '9:16', '16:9', or '1:1'."
            
        return True, ""
