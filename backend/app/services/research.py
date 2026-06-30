from sqlalchemy.orm import Session
from backend.app.providers.research import ResearchProvider
from backend.app.services.prompt import PromptService

class ResearchService:
    """Service responsible for investigating script facts and styling topics.

    Responsibilities:
        - Analyze script keywords.
        - Dispatch parallel queries to research search providers.
        - Structure response feeds into text summaries for the scene planner.
    """

    def __init__(self, db: Session, research_provider: ResearchProvider, prompt_service: PromptService):
        """Initializes ResearchService.

        Args:
            db: SQLAlchemy relational database session.
            research_provider: Injected search API provider adapter.
            prompt_service: Injected prompt compiler helper.
        """
        self.db = db
        self.research_provider = research_provider
        self.prompt_service = prompt_service

    async def execute_project_research(self, project_id: str, title: str, script: str) -> str:
        """Triggers queries to gather background information.

        Args:
            project_id: Active project ID.
            title: Video project title.
            script: Raw video script.

        Returns:
            A string payload containing aggregated research summaries.
        """
        # Architectural Placeholder: To be implemented in Phase 3
        return ""
