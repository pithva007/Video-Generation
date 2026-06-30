import os
from typing import Dict, Any

class PromptService:
    """Service responsible for loading, formatting, and compiling prompt files from disk.

    Responsibilities:
        - Read templates from prompts/ directory.
        - Validate expected placeholder variables.
        - Merge configurations with prompt skeletons.
    """

    def __init__(self, prompts_directory: str = "prompts"):
        """Initializes the PromptService.

        Args:
            prompts_directory: Relative or absolute path to template folder.
        """
        self.prompts_directory = prompts_directory

    def compile_prompt(self, template_name: str, variables: Dict[str, Any]) -> str:
        """Loads and formats a template with dynamic inputs.

        Args:
            template_name: The file name of the target prompt (e.g. planner_prompt.md).
            variables: Keyword mappings to substitute inside the markdown template.

        Returns:
            The completed, fully resolved prompt string.

        Raises:
            FileNotFoundError: If prompt template file does not exist.
        """
        filepath = os.path.join(self.prompts_directory, template_name)
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"Prompt template {template_name} not found at {filepath}")
        
        with open(filepath, "r", encoding="utf-8") as f:
            template = f.read()
            
        return template.format(**variables)
