"""`gita models`: watch the catalogue of models on Vertex AI."""

import argparse
import os
from collections.abc import Callable
from datetime import date

from gita.cli.setup import _open_store, _operator_mailer, store_options
from gita.evals.models import (
    Catalogue,
    CatalogueError,
    compare,
    describe,
    fetch_catalogue,
    in_use_problems,
)
from gita.ingest.pipeline import read_manifest


def _access_token() -> str:
    import google.auth
    import google.auth.transport.requests

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(google.auth.transport.requests.Request())  # type: ignore[no-untyped-call]
    return str(credentials.token)


MODELS_KEY = "evals/models.json"


def _models_watch(
    args: argparse.Namespace,
    fetch: Callable[[str, date], Catalogue] | None = None,
) -> int:
    """Compare today's model catalogue with the saved copy and report what changed."""
    manifest = read_manifest(args.pack_dir / "manifest.json")
    project = args.project or os.environ.get("GCP_PROJECT_ID", "")
    objects = _open_store(args)
    if not project or objects is None:
        print("models: set --project or GCP_PROJECT_ID, and --bucket, GITA_BUCKET or --store-dir")
        return 2
    today = date.today()
    try:
        now = fetch(project, today) if fetch else fetch_catalogue(_access_token, project, today)
    except CatalogueError as error:
        print(f"models: {error}")
        return 1
    saved = objects.read(MODELS_KEY)
    problems = in_use_problems(now, manifest.models_in_use())
    mailer = _operator_mailer() if args.notify else None
    if saved is None:
        objects.write(MODELS_KEY, now.model_dump_json().encode("utf-8"))
        ga = sum(model.generally_available for model in now.models)
        print(f"models: first look; saved {len(now.models)} models ({ga} generally available)")
        if problems:
            warning = describe(compare(now, now), problems)
            print(warning)
            if mailer is not None:
                mailer.send(
                    subject=f"Gita agent: a model we depend on needs a look ({today.isoformat()})",
                    text=warning,
                )
                print("models: the operator has been emailed")
        return 0
    change = compare(Catalogue.model_validate_json(saved), now)
    summary = describe(change, problems)
    if not change.anything and not problems:
        print(f"models: no change since the last look ({len(now.models)} models)")
        return 0
    print(summary)
    if mailer is not None:
        mailer.send(
            subject=f"Gita agent: model catalogue changed ({today.isoformat()})", text=summary
        )
        print("models: the operator has been emailed")
    objects.write(MODELS_KEY, now.model_dump_json().encode("utf-8"))
    return 0


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    models = commands.add_parser("models", help="the catalogue of models on Vertex AI")
    models_commands = models.add_subparsers(
        dest="models_command", metavar="<action>", required=True
    )
    watch = models_commands.add_parser(
        "watch", help="compare the catalogue with the saved copy and report what changed"
    )
    store_options(watch)
    watch.set_defaults(run=_models_watch)
