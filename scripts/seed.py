# ==============================================================================
# DATABASE SEED SCRIPT
# ==============================================================================
import sys
import os

# Adjust path to import backend modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.core.database import SessionLocal
from backend.app.core.security import get_password_hash
from backend.app.models.user import User, Settings
from backend.app.services.workspace import WorkspaceService

def seed_database():
    """Inserts default admin developer credentials and configuration settings."""
    db = SessionLocal()
    try:
        # Check if user already exists
        admin = db.query(User).filter(User.email == "admin@domain.com").first()
        if admin:
            print("Database already seeded.")
            return

        print("Seeding database...")
        # Create default admin user
        admin_user = User(
            email="admin@domain.com",
            hashed_password=get_password_hash("admin123"),
            is_active=True
        )
        db.add(admin_user)
        db.flush()  # Retrieve generated UUID

        # Assign default video system preferences
        admin_settings = Settings(
            user_id=admin_user.id,
            default_aspect_ratio="9:16",
            default_style="cinematic"
        )
        db.add(admin_settings)

        # The frontend has no workspace-creation UI, so an account without a
        # workspace cannot create projects — seed a default one.
        WorkspaceService(db).create_workspace(
            user_id=str(admin_user.id), name="Default Workspace"
        )
        db.commit()
        print("Database successfully seeded with admin account.")
    except Exception as e:
        db.rollback()
        print(f"Error during seeding: {e}")
        sys.exit(1)
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
