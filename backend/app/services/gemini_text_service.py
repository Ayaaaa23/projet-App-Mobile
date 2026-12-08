import logging
from typing import TypeVar

from google import genai
from google.genai.errors import APIError
import httpx2
from pydantic import BaseModel, SecretStr, ValidationError

from backend.app.models.enums import AdLanguage
from backend.app.schemas.ai import GeneratedScript, GeneratedSlogans
from backend.app.services.text_prompts import BASE_SYSTEM_INSTRUCTION, build_prompt
from backend.app.services.text_service import (
    BrandBrief,
    ScriptContent,
    TextServiceError,
)

logger = logging.getLogger(__name__)
Payload = TypeVar("Payload", bound=BaseModel)


class GeminiTextService:
    def __init__(self, api_key: SecretStr | None, model: str) -> None:
        self._api_key = api_key
        self._model = model

    def generate_slogans(
        self,
        brand: BrandBrief,
        language: AdLanguage,
        tone: str,
        count: int,
    ) -> list[str]:
        prompt = build_prompt(
            brand=brand,
            language=language,
            tone=tone,
            task=(
                f"Propose exactement {count} slogans publicitaires distincts. "
                "Chaque slogan doit être court, mémorable et adapté à la marque. "
                "Réponds avec un objet JSON contenant uniquement le champ "
                '"slogans", un tableau de chaînes.'
            ),
            extra={"count": count},
        )
        result = self._generate(
            prompt,
            GeneratedSlogans,
            {
                "type": "object",
                "properties": {
                    "slogans": {
                        "type": "array",
                        "items": {"type": "string"},
                    }
                },
                "required": ["slogans"],
            },
        )
        slogans = [slogan.strip() for slogan in result.slogans]
        if len(slogans) != count or any(not slogan for slogan in slogans):
            raise TextServiceError(
                502,
                "Gemini a renvoyé un nombre ou un contenu de slogans invalide.",
            )
        return slogans

    def generate_script(
        self,
        brand: BrandBrief,
        language: AdLanguage,
        tone: str,
        duration_seconds: int,
        slogan: str | None,
    ) -> ScriptContent:
        prompt = build_prompt(
            brand=brand,
            language=language,
            tone=tone,
            task=(
                f"Écris un script publicitaire audio d'environ {duration_seconds} "
                "secondes. Le texte doit être fluide à l'oral et adapté à la durée. "
                "Réponds avec un objet JSON contenant uniquement les champs "
                '"slogan" et "script".'
            ),
            extra={"duration_seconds": duration_seconds, "slogan": slogan},
        )
        result = self._generate(
            prompt,
            GeneratedScript,
            {
                "type": "object",
                "properties": {
                    "slogan": {"type": "string"},
                    "script": {"type": "string"},
                },
                "required": ["slogan", "script"],
            },
        )
        generated_slogan = (slogan or result.slogan).strip()
        script = result.script.strip()
        if not generated_slogan or not script:
            raise TextServiceError(
                502,
                "Gemini a renvoyé un slogan ou un script vide.",
            )
        return ScriptContent(slogan=generated_slogan, script=script)

    def _generate(
        self,
        prompt: str,
        payload_type: type[Payload],
        response_schema: dict[str, object],
    ) -> Payload:
        if self._api_key is None or not self._api_key.get_secret_value().strip():
            raise TextServiceError(
                503,
                "Le service Gemini n'est pas configuré. Ajoutez GEMINI_API_KEY au fichier backend/.env.",
            )

        try:
            with genai.Client(api_key=self._api_key.get_secret_value()) as client:
                interaction = client.interactions.create(
                    model=self._model,
                    system_instruction=BASE_SYSTEM_INSTRUCTION,
                    input=prompt,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": response_schema,
                    },
                )
        except APIError as exc:
            logger.warning("Gemini API request failed with HTTP status %s", exc.code)
            if exc.code == 429:
                raise TextServiceError(
                    429,
                    "Quota ou limite de débit Gemini atteint. Réessaie plus tard.",
                ) from None
            if exc.code in (401, 403):
                raise TextServiceError(
                    502,
                    "Gemini a refusé la clé ou le projet. Vérifie la configuration Gemini.",
                ) from None
            if exc.code == 402:
                raise TextServiceError(
                    502,
                    "Le compte Gemini nécessite une vérification de facturation ou de crédit.",
                ) from None
            if exc.code >= 500:
                raise TextServiceError(
                    503,
                    "Le service Gemini est temporairement indisponible.",
                ) from None
            raise TextServiceError(
                502,
                "Gemini n'a pas pu générer le contenu demandé.",
            ) from None
        except httpx2.HTTPError:
            logger.warning("Gemini request failed due to a network error")
            raise TextServiceError(
                503,
                "Impossible de joindre Gemini pour le moment. Réessaie plus tard.",
            ) from None

        output_text = interaction.output_text
        if not isinstance(output_text, str) or not output_text.strip():
            raise TextServiceError(502, "Gemini a renvoyé une réponse vide.")
        try:
            return payload_type.model_validate_json(output_text)
        except ValidationError as exc:
            raise TextServiceError(
                502,
                "La réponse de Gemini ne respecte pas le format attendu.",
            ) from exc
