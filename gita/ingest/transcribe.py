"""The one place that calls the model for transcription.

``Transcriber`` is the seam: unit tests use a fake, and only ``VertexTranscriber``
touches the network. It sends a clip of a YouTube video, by URL and offsets, to Gemini
on Vertex AI and asks for a transcript and translation as JSON.
"""

import logging
import time
from typing import Any, Protocol

from pydantic import Field

from gita.ingest.windows import Window
from gita.models import Record

logger = logging.getLogger(__name__)

TIMEOUT_MS = 600_000
ATTEMPTS = 3
MAX_OUTPUT_TOKENS = 32_000

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "confidence": {"type": "STRING", "enum": ["high", "medium", "low"]},
        "confidence_reason": {"type": "STRING"},
        "segments": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "start": {"type": "STRING"},
                    "end": {"type": "STRING"},
                    "telugu": {"type": "STRING"},
                    "english": {"type": "STRING"},
                    "verse_refs": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "other_refs": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["start", "end", "telugu", "english", "verse_refs", "other_refs"],
            },
        },
    },
    "required": ["confidence", "confidence_reason", "segments"],
}


class WindowResult(Record):
    """What came back for one window: the raw JSON text and what it cost in tokens."""

    raw_json: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    seconds: float = Field(ge=0)


class TranscriptionError(RuntimeError):
    """The model could not be reached, or did not finish, after every attempt."""


class Transcriber(Protocol):
    def transcribe(self, video_id: str, window: Window, prompt: str) -> WindowResult: ...


def video_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


class VertexTranscriber:
    """Gemini on Vertex AI, authenticated by Application Default Credentials."""

    def __init__(self, project: str, model_id: str, location: str = "global") -> None:
        from google import genai
        from google.genai import types

        self._types = types
        self._model_id = model_id
        self._client = genai.Client(
            vertexai=True,
            project=project,
            location=location,
            http_options=types.HttpOptions(timeout=TIMEOUT_MS),
        )

    def transcribe(self, video_id: str, window: Window, prompt: str) -> WindowResult:
        types = self._types
        clip = types.Part(
            file_data=types.FileData(file_uri=video_url(video_id), mime_type="video/*"),
            video_metadata=types.VideoMetadata(
                start_offset=f"{window.clip_start_s}s", end_offset=f"{window.clip_end_s}s"
            ),
        )
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=RESPONSE_SCHEMA,
            temperature=0,
            media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        last_error: Exception | None = None
        for attempt in range(1, ATTEMPTS + 1):
            started = time.monotonic()
            try:
                response = self._client.models.generate_content(
                    model=self._model_id,
                    contents=[types.Content(role="user", parts=[clip, types.Part(text=prompt)])],
                    config=config,
                )
                text = response.text
                if not text:
                    raise TranscriptionError("the model returned no text")
                usage = response.usage_metadata
                output = (
                    (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
                    if usage
                    else 0
                )
                return WindowResult(
                    raw_json=text,
                    input_tokens=(usage.prompt_token_count or 0) if usage else 0,
                    output_tokens=output,
                    seconds=time.monotonic() - started,
                )
            except Exception as error:  # noqa: BLE001 - any SDK failure is retried, then reported
                last_error = error
                logger.warning(
                    "transcription attempt %d of %d failed for %s %s (%s)",
                    attempt,
                    ATTEMPTS,
                    video_id,
                    window.name,
                    type(error).__name__,
                )
                if attempt < ATTEMPTS:
                    time.sleep(10 * attempt)
        raise TranscriptionError(
            f"{video_id} {window.name}: no result after {ATTEMPTS} attempts"
        ) from last_error
