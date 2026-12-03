from __future__ import annotations

import unittest
from datetime import date, timedelta
from unittest.mock import patch

from typer.testing import CliRunner

from alloggiati_cli.cli import app, validate_range
from alloggiati_cli.client import ApiError


class CliContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = CliRunner()
        self.structure_id = "00000000-0000-4000-8000-000000000001"

    def test_profile_list_projects_only_safe_contract_fields(self) -> None:
        response = {
            "data": [
                {
                    "id": self.structure_id,
                    "display_name": "Synthetic apartment",
                    "apartment_ids": ["APT-1"],
                    "vault_reference": "local://synthetic",
                    "password": "must-not-print",
                }
            ],
            "meta": {"contract_version": "0.1.0", "count": 1},
        }
        with patch("alloggiati_cli.cli.ApiClient.request_json", return_value=response):
            result = self.runner.invoke(app, ["profile", "list"])
        self.assertEqual(result.exit_code, 0, result.stdout)
        self.assertIn("Synthetic apartment", result.stdout)
        self.assertNotIn("must-not-print", result.stdout)

    def test_job_start_sends_contract_body_and_idempotency_key(self) -> None:
        captured: dict[str, object] = {}

        def request(_client: object, method: str, path: str, **kwargs: object) -> dict[str, object]:
            captured.update(method=method, path=path, **kwargs)
            return {
                "id": "00000000-0000-4000-8000-000000000002",
                "structure_id": self.structure_id,
                "state": "pending",
                "from": "2025-01-02",
                "to": "2025-01-03",
                "contract_version": "0.1.0",
            }

        start = date.today() - timedelta(days=3)
        end = date.today() - timedelta(days=2)
        with patch("alloggiati_cli.cli.ApiClient.request_json", new=request):
            result = self.runner.invoke(
                app,
                [
                    "job",
                    "start",
                    "--structure-id",
                    self.structure_id,
                    "--from",
                    start.isoformat(),
                    "--to",
                    end.isoformat(),
                ],
            )
        self.assertEqual(result.exit_code, 0, result.stdout)
        body = captured["body"]
        self.assertIsInstance(body, dict)
        self.assertEqual(body["structure_id"], self.structure_id)
        self.assertEqual(len(body["idempotency_key"]), 64)

    def test_current_day_is_rejected(self) -> None:
        with self.assertRaises(Exception):
            validate_range("2025-01-01", "2025-01-02", today=date(2025, 1, 2))

    def test_api_error_does_not_dump_detail(self) -> None:
        error = ApiError(422, code="invalid_date", request_id="req-1", message="backend rejected the request")
        with patch("alloggiati_cli.cli.ApiClient.request_json", side_effect=error):
            result = self.runner.invoke(
                app,
                [
                    "archive",
                    "search",
                    "--structure-id",
                    self.structure_id,
                    "--from",
                    (date.today() - timedelta(days=3)).isoformat(),
                    "--to",
                    (date.today() - timedelta(days=2)).isoformat(),
                ],
            )
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("invalid_date", result.output)
        self.assertNotIn("guest secret", result.output)


if __name__ == "__main__":
    unittest.main()
