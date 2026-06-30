import pytest
from backend.app.services.validation import ValidationService

def test_validation_service_success():
    service = ValidationService()
    is_valid, err = service.validate_project_input(
        title="Supermassive Black Holes",
        script="A black hole is a region of spacetime where gravity is so strong...",
        duration=30.0,
        aspect_ratio="9:16"
    )
    assert is_valid is True
    assert err == ""


def test_validation_service_invalid_title():
    service = ValidationService()
    is_valid, err = service.validate_project_input(
        title="",
        script="A black hole is a region of spacetime...",
        duration=30.0,
        aspect_ratio="9:16"
    )
    assert is_valid is False
    assert "Title must be between" in err


def test_validation_service_invalid_duration():
    service = ValidationService()
    is_valid, err = service.validate_project_input(
        title="Valid Title",
        script="A black hole is a region of spacetime...",
        duration=1.0,
        aspect_ratio="9:16"
    )
    assert is_valid is False
    assert "Duration must be between" in err


def test_validation_service_invalid_aspect_ratio():
    service = ValidationService()
    is_valid, err = service.validate_project_input(
        title="Valid Title",
        script="A black hole is a region of spacetime...",
        duration=30.0,
        aspect_ratio="21:9"
    )
    assert is_valid is False
    assert "Aspect ratio must be" in err
