"""Shared helpers and prompt builders for CareerPilot AI agents."""

import json

from database.models import Profile
from integrations.ollama_client import OllamaClient
from services.safety_service import extract_verified_facts


def get_llm_client() -> OllamaClient:
    """Return configured local Ollama client wrapper."""
    return OllamaClient()


def format_profile_for_prompt(profile: Profile) -> str:
    """Serialize strictly verified candidate profile facts into prompt context."""
    facts = extract_verified_facts(profile)
    return json.dumps(facts, indent=2, ensure_ascii=False)
