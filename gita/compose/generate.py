"""The one place composition calls the model. ``Generator`` is the seam for tests."""

import json
import logging
import time
from typing import Any, Protocol

from google.genai import types

logger = logging.getLogger(__name__)

ATTEMPTS = 3
RETRY_WAIT_S = 5
MAX_OUTPUT_TOKENS = 4000
TEMPERATURE = 0.2


class GenerationError(RuntimeError):
    """The model could not be reached, or returned nothing usable, after every attempt."""


class Generator(Protocol):
    def generate(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]: ...


class VertexGenerator:
    """Gemini on Vertex AI returning JSON. The client is passed in so tests can fake it."""

    def __init__(self, client: Any, model_id: str) -> None:
        self._client = client
        self._model_id = model_id

    def generate(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(1, ATTEMPTS + 1):
            try:
                response = self._client.models.generate_content(
                    model=self._model_id,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=TEMPERATURE,
                        max_output_tokens=MAX_OUTPUT_TOKENS,
                    ),
                )
                data = json.loads(response.text or "")
                if not isinstance(data, dict):
                    raise GenerationError("the model did not return an object")
                return data
            except Exception as error:  # any SDK or parsing failure is retried, then reported
                last_error = error
                logger.warning(
                    "generation attempt %d of %d failed (%s)",
                    attempt,
                    ATTEMPTS,
                    type(error).__name__,
                )
                if attempt < ATTEMPTS:
                    time.sleep(RETRY_WAIT_S * attempt)
        raise GenerationError(f"no result after {ATTEMPTS} attempts") from last_error
