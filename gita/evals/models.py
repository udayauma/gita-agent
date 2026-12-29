"""Watching the catalogue of models.

Vertex AI reports a model's name and launch stage and nothing else: no release date,
no ranking, no price. So "the latest model" cannot be read from it. What can be known
is what changed since we last looked: a name that is new, a name that has gone, a
stage that moved. A saved copy of the list is compared with a fresh one, and the
differences are reported. Whether a new model is better is for the evals to say.

Only generally available models are offered as candidates (the owner's rule).
"""

import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date

from pydantic import Field

from gita.models import Record

CATALOGUE_URL = (
    "https://aiplatform.googleapis.com/v1beta1/publishers/google/models"
    "?pageSize=200&listAllVersions=true"
)
TIMEOUT_S = 30
ATTEMPTS = 3
RETRY_WAIT_S = 3

logger = logging.getLogger(__name__)
GA = "GA"


class CatalogueError(RuntimeError):
    """The model catalogue could not be read."""


class ModelEntry(Record):
    name: str = Field(min_length=1)
    launch_stage: str = ""

    @property
    def generally_available(self) -> bool:
        return self.launch_stage == GA


class Catalogue(Record):
    """The models visible to the project on one day."""

    seen_on: date
    models: tuple[ModelEntry, ...]

    def by_name(self) -> dict[str, ModelEntry]:
        return {model.name: model for model in self.models}


class CatalogueChange(Record):
    """What is different between two looks at the catalogue."""

    added: tuple[ModelEntry, ...] = ()
    removed: tuple[ModelEntry, ...] = ()
    stage_changed: tuple[tuple[str, str, str], ...] = ()  # name, before, after

    @property
    def anything(self) -> bool:
        return bool(self.added or self.removed or self.stage_changed)

    @property
    def new_candidates(self) -> tuple[str, ...]:
        """Models worth evaluating: newly seen and GA, or newly promoted to GA."""
        names = [model.name for model in self.added if model.generally_available]
        names += [name for name, _, after in self.stage_changed if after == GA]
        return tuple(sorted(set(names)))


def parse_catalogue(payload: dict[str, object], seen_on: date) -> Catalogue:
    raw = payload.get("publisherModels")
    if not isinstance(raw, list):
        raise CatalogueError("the catalogue response has no list of models")
    entries: dict[str, ModelEntry] = {}
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = item["name"].rsplit("/", 1)[-1]
        entries[name] = ModelEntry(name=name, launch_stage=str(item.get("launchStage", "")))
    if not entries:
        raise CatalogueError("the catalogue response lists no models")
    return Catalogue(seen_on=seen_on, models=tuple(entries[name] for name in sorted(entries)))


def fetch_catalogue(
    token: Callable[[], str], project: str, seen_on: date, url: str = CATALOGUE_URL
) -> Catalogue:
    """Read the catalogue from Vertex AI. ``token`` supplies an access token."""
    request = urllib.request.Request(  # noqa: S310 - fixed https URL
        url, headers={"Authorization": f"Bearer {token()}", "x-goog-user-project": project}
    )
    payload: object = None
    last = "no attempt was made"
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310
                payload = json.load(response)
            break
        except urllib.error.HTTPError as error:
            last = f"HTTP {error.code}"
            # A refusal (bad credentials, no permission) will not improve by asking again.
            if error.code not in (429, 500, 502, 503, 504):
                raise CatalogueError(f"could not read the model catalogue ({last})") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            last = type(error).__name__
        logger.warning("catalogue attempt %d of %d failed (%s)", attempt, ATTEMPTS, last)
        if attempt < ATTEMPTS:
            time.sleep(RETRY_WAIT_S * attempt)
    else:
        raise CatalogueError(f"could not read the model catalogue ({last})")
    if not isinstance(payload, dict):
        raise CatalogueError("the catalogue response is not an object")
    return parse_catalogue(payload, seen_on)


def compare(before: Catalogue, after: Catalogue) -> CatalogueChange:
    old, new = before.by_name(), after.by_name()
    return CatalogueChange(
        added=tuple(new[name] for name in sorted(new.keys() - old.keys())),
        removed=tuple(old[name] for name in sorted(old.keys() - new.keys())),
        stage_changed=tuple(
            (name, old[name].launch_stage, new[name].launch_stage)
            for name in sorted(old.keys() & new.keys())
            if old[name].launch_stage != new[name].launch_stage
        ),
    )


def in_use_problems(after: Catalogue, in_use: dict[str, str]) -> list[str]:
    """Trouble with the models the project names: missing, or no longer GA."""
    known = after.by_name()
    problems: list[str] = []
    for role, name in sorted(in_use.items()):
        if name not in known:
            problems.append(f"{role} uses {name}, which is no longer in the catalogue")
        elif not known[name].generally_available:
            problems.append(f"{role} uses {name}, whose stage is {known[name].launch_stage}")
    return problems


def describe(change: CatalogueChange, problems: list[str]) -> str:
    """A plain-text summary for the operator's email."""
    lines: list[str] = []
    if problems:
        lines += ["Models we depend on:"] + [f"  - {problem}" for problem in problems] + [""]
    if change.new_candidates:
        lines += ["New generally available models to evaluate:"]
        lines += [f"  - {name}" for name in change.new_candidates] + [""]
    others = [model for model in change.added if not model.generally_available]
    if others:
        lines += ["New, not yet generally available (ignored until they are):"]
        lines += [f"  - {model.name} ({model.launch_stage or 'no stage'})" for model in others]
        lines += [""]
    other_stages = [item for item in change.stage_changed if item[2] != GA]
    if other_stages:
        lines += ["Launch stage changed:"]
        lines += [
            f"  - {name}: {before or 'none'} to {after or 'none'}"
            for name, before, after in other_stages
        ]
        lines += [""]
    if change.removed:
        lines += ["No longer listed:"] + [f"  - {model.name}" for model in change.removed] + [""]
    return "\n".join(lines).strip()
