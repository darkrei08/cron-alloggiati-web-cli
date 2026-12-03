"""Typer commands for the backend contract v0.1.0."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

import typer

from .client import ApiClient, ApiError

app = typer.Typer(help="Safe local operator commands for Alloggiati Archive.")
profile_app = typer.Typer(help="Manage structure profiles.")
date_app = typer.Typer(help="Validate receipt date ranges.")
job_app = typer.Typer(help="Start and inspect receipt jobs.")
archive_app = typer.Typer(help="Search verified archive entries.")
vault_app = typer.Typer(help="Local vault boundaries.")
export_app = typer.Typer(help="Archive export boundaries.")
backup_app = typer.Typer(help="Backup verification boundaries.")

app.add_typer(profile_app, name="profile")
app.add_typer(date_app, name="date")
app.add_typer(job_app, name="job")
app.add_typer(archive_app, name="archive")
app.add_typer(vault_app, name="vault")
app.add_typer(export_app, name="export")
app.add_typer(backup_app, name="backup")

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@app.callback()
def main(
    ctx: typer.Context,
    base_url: str = typer.Option(
        "http://localhost:8000",
        "--base-url",
        envvar="ALLOGGIATI_API_URL",
        help="Backend URL (not a credential).",
    ),
    timeout: float = typer.Option(10.0, "--timeout", min=0.1, help="HTTP timeout in seconds."),
) -> None:
    """Use the local backend contract without handling portal credentials."""
    ctx.ensure_object(dict)
    ctx.obj.update(base_url=base_url, timeout=timeout)


def _api(ctx: typer.Context) -> ApiClient:
    try:
        return ApiClient(ctx.obj["base_url"], ctx.obj["timeout"])
    except (KeyError, ValueError) as exc:
        raise typer.BadParameter(str(exc), param_hint="--base-url") from None


def _request(ctx: typer.Context, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    try:
        return _api(ctx).request_json(method, path, **kwargs)
    except ApiError as exc:
        _fail(str(exc))


def _fail(message: str) -> None:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=1)


def _json(value: Any) -> None:
    typer.echo(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _required_uuid(value: str, name: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise typer.BadParameter("must be a UUID", param_hint=name) from None


def _parse_date(value: str, name: str) -> date:
    if not _DATE_RE.fullmatch(value):
        raise typer.BadParameter("must use YYYY-MM-DD", param_hint=name)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise typer.BadParameter("must be a valid calendar date", param_hint=name) from None


def validate_range(from_value: str, to_value: str, *, today: date | None = None) -> tuple[date, date]:
    start = _parse_date(from_value, "--from")
    end = _parse_date(to_value, "--to")
    today = today or datetime.now(timezone.utc).date()
    earliest = today - timedelta(days=30)
    latest = today - timedelta(days=1)
    if start > end:
        raise typer.BadParameter("--from must not be after --to")
    if start < earliest or end > latest:
        raise typer.BadParameter(
            f"range must be within {earliest.isoformat()} through {latest.isoformat()} (today excluded)"
        )
    return start, end


def _meta(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("backend returned invalid metadata")
    return {key: value.get(key) for key in ("contract_version", "count") if key in value}


def _profile(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("backend returned an invalid profile")
    return {key: value.get(key) for key in ("id", "display_name", "apartment_ids", "vault_reference")}


def _job(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("backend returned an invalid job")
    return {
        key: value.get(key)
        for key in (
            "id",
            "structure_id",
            "state",
            "from",
            "to",
            "contract_version",
            "resume_cursor",
            "last_error_code",
        )
        if key in value
    }


def _archive_entry(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("backend returned an invalid archive entry")
    return {
        key: value.get(key)
        for key in ("structure_id", "receipt_date", "protocol", "sha256", "verification_status")
        if key in value
    }


@profile_app.command("list")
def profile_list(ctx: typer.Context) -> None:
    """List structure profiles visible to the local operator."""
    response = _request(ctx, "GET", "/api/v1/structures")
    data = response.get("data")
    if not isinstance(data, list):
        _fail("backend returned an invalid profile list")
    _json({"data": [_profile(item) for item in data], "meta": _meta(response.get("meta"))})


@date_app.command("validate")
def date_validate(
    ctx: typer.Context,
    from_: str = typer.Option(..., "--from", help="First receipt date (YYYY-MM-DD)."),
    to: str = typer.Option(..., "--to", help="Last receipt date (YYYY-MM-DD)."),
) -> None:
    """Check the official 30-day window, excluding today."""
    start, end = validate_range(from_, to)
    _json({"from": start.isoformat(), "to": end.isoformat(), "valid": True})


@job_app.command("start")
def job_start(
    ctx: typer.Context,
    structure_id: str = typer.Option(..., "--structure-id"),
    from_: str = typer.Option(..., "--from"),
    to: str = typer.Option(..., "--to"),
) -> None:
    """Start an idempotent receipt retrieval job."""
    structure_id = _required_uuid(structure_id, "--structure-id")
    start, end = validate_range(from_, to)
    idempotency_key = hashlib.sha256(f"{structure_id}:{start}:{end}".encode()).hexdigest()
    response = _request(
        ctx,
        "POST",
        "/api/v1/jobs",
        body={
            "structure_id": structure_id,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "idempotency_key": idempotency_key,
        },
    )
    _json(_job(response))


@job_app.command("status")
def job_status(ctx: typer.Context, job_id: str = typer.Option(..., "--job-id")) -> None:
    """Show safe state for a receipt retrieval job."""
    job_id = _required_uuid(job_id, "--job-id")
    _json(_job(_request(ctx, "GET", f"/api/v1/jobs/{job_id}")))


@archive_app.command("search")
def archive_search(
    ctx: typer.Context,
    structure_id: str = typer.Option(..., "--structure-id"),
    from_: str = typer.Option(..., "--from"),
    to: str = typer.Option(..., "--to"),
    protocol: str | None = typer.Option(None, "--protocol"),
    limit: int = typer.Option(50, "--limit", min=1, max=100),
) -> None:
    """Search verified archive metadata without downloading receipt bodies."""
    structure_id = _required_uuid(structure_id, "--structure-id")
    if protocol is not None and len(protocol) > 64:
        raise typer.BadParameter("must be at most 64 characters", param_hint="--protocol")
    start, end = validate_range(from_, to)
    response = _request(
        ctx,
        "GET",
        "/api/v1/archive",
        query={
            "structure_id": structure_id,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "protocol": protocol,
            "limit": limit,
        },
    )
    data = response.get("data")
    if not isinstance(data, list):
        _fail("backend returned an invalid archive list")
    _json({"data": [_archive_entry(item) for item in data], "meta": _meta(response.get("meta"))})


def _unsupported(message: str) -> None:
    _fail(message)


@app.command("login")
def login() -> None:
    """Explain the local-only login boundary; never accepts credentials as options."""
    _unsupported("login is a local-safe boundary: no login endpoint exists in contract 0.1.0")


@vault_app.command("setup")
def vault_setup() -> None:
    """Explain the local vault setup boundary."""
    _unsupported("vault setup is not implemented: configure a local OS-keychain or encrypted-vault reference")


@export_app.command("request")
def export_request() -> None:
    """Explain the export boundary until an export endpoint is contracted."""
    _unsupported("export is not implemented: no export endpoint exists in contract 0.1.0")


@backup_app.command("verify")
def backup_verify() -> None:
    """Explain the backup boundary until a backup endpoint is contracted."""
    _unsupported("backup verification is not implemented: no backup endpoint exists in contract 0.1.0")


if __name__ == "__main__":
    app()
