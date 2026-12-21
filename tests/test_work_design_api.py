from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from jsonschema import Draft202012Validator

if __package__:
    from .isolated_api import create_app
else:
    from isolated_api import create_app

from cgg_api.runtime import RuntimeSettings
from context_core.pipeline import ContextPipeline


SCHEMA_ROOT = Path(__file__).resolve().parents[1] / "contracts" / "schemas"
CALLER_SECRET = "test-shared-secret"


def _validate_schema(kind: str, payload: dict[str, object]) -> None:
    path = SCHEMA_ROOT / f"work-design-context-projection-{kind}.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(
        schema, format_checker=Draft202012Validator.FORMAT_CHECKER
    ).validate(payload)


def _payload(**overrides: object) -> dict[str, object]:
    context = str(overrides.pop("context", '{"package":"example","API_TOKEN":"secret-value"}'))
    payload: dict[str, object] = {
        "schema_version": 1,
        "request_id": "request-991-api-1",
        "correlation_id": "correlation-991-api-1",
        "idempotency_key": "work-design-991-api-1",
        "workflow_session_id": "session-991-api-1",
        "execution_id": "execution-991-api-1",
        "delivery_id": "delivery-884",
        "package_ref": "openproject://work_packages/991",
        "source_ref": "git://context-governance-gateway/example",
        "source_revision": "c06452ddcf2dedd71299db623c39578142deb89c",
        "operator": {"id": "operator:workspace-owner"},
        "task": {
            "kind": "context_advice",
            "contract_ref": "oos.delivery-work-design.v1",
            "version": "1.0",
            "output_schema_ref": "contract://oos/work-design/assist-result.v1",
            "model_profile_id": "delivery-work-design-advisor-v1",
        },
        "requested_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "context": context,
        "context_digest": f"sha256:{hashlib.sha256(context.encode('utf-8')).hexdigest()}",
        "budget_tokens": 4_000,
    }
    payload.update(overrides)
    return payload


class WorkDesignApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_reads_never_echo_sensitive_source_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = ContextPipeline(root).project_text(
                "ordinary note", source_label="review", profile_name="developer", budget_tokens=200,
            )
            app = create_app(RuntimeSettings(root=root, runtime_profile_state="active"))
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                for kind in ("packet", "receipt", "manifest"):
                    url = f"/v1/context/{kind}s/{result['artifact_id']}"
                    path = root / result[f"{kind}_path"]
                    original = path.read_text()
                    self.assertEqual((await client.get(url)).status_code, 200)
                    legacy = json.dumps({**json.loads(original), "source": {"label": 'PASSWORD="demo marker"'}})
                    path.write_text(legacy)
                    denied = await client.get(url)
                    self.assertEqual(denied.status_code, 409)
                    self.assertNotIn("marker", denied.text)
                    self.assertEqual(path.read_text(), legacy)
                    path.write_text(original)

    async def test_complete_architecture_exceeds_old_budget_without_losing_its_tail(self) -> None:
        context = json.dumps({"draft_scope": {"architecture": "retained responsibility and interaction " * 1800,
                                             "tail": "FINAL_VIEW_MUST_REACH_THE_ADVISOR"}})
        payload = _payload(context=context, budget_tokens=32_000)
        _validate_schema("request", payload)
        with tempfile.TemporaryDirectory() as tmp:
            settings = RuntimeSettings(root=Path(tmp), runtime_profile_state="active",
                                       work_design_caller_shared_secret=CALLER_SECRET)
            self.assertEqual(settings.agent_console_max_budget_tokens, 8_000)
            self.assertEqual(settings.refinement_max_budget_tokens, 32_000)
            headers = {"x-cgg-caller-id": "operator-orchestration-service", "x-cgg-caller-secret": CALLER_SECRET}
            async with AsyncClient(transport=ASGITransport(app=create_app(settings)), base_url="http://test") as client:
                complete = await client.post("/v1/context/work-design/projections", json=payload, headers=headers)
                limited = await client.post("/v1/context/work-design/projections", json={**payload,
                    "idempotency_key": "smaller-architecture-budget", "budget_tokens": 8_000}, headers=headers)
            self.assertEqual(complete.status_code, 200, complete.text)
            self.assertEqual(complete.json()["binding"]["budget_tokens"], payload["budget_tokens"])
            _validate_schema("result", complete.json())
            self.assertIn("FINAL_VIEW_MUST_REACH_THE_ADVISOR", complete.json()["content"])
            self.assertEqual(limited.status_code, 413, limited.text)
            self.assertEqual(limited.json()["detail"]["code"], "context_projection_oversized")

    async def test_api_projects_and_replays_receipt_bound_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(
                RuntimeSettings(
                    root=Path(tmp),
                    runtime_profile_state="active",
                    work_design_caller_shared_secret=CALLER_SECRET,
                )
            )
            headers = {
                "x-cgg-caller-id": "operator-orchestration-service",
                "x-cgg-caller-secret": CALLER_SECRET,
            }
            payload = _payload()
            _validate_schema("request", payload)
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                first = await client.post(
                    "/v1/context/work-design/projections", json=payload, headers=headers
                )
                replay = await client.post(
                    "/v1/context/work-design/projections", json=payload, headers=headers
                )
                readback = await client.get(
                    "/v1/context/work-design/projections/work-design-991-api-1",
                    headers=headers,
                )

            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(replay.status_code, 200, replay.text)
            self.assertEqual(readback.status_code, 200, readback.text)
            self.assertFalse(first.json()["replayed"])
            self.assertTrue(replay.json()["replayed"])
            self.assertEqual(readback.json()["status"], "ready")
            self.assertNotIn("secret-value", first.text)
            self.assertIn('"budget_tokens":4000', first.json()["content"])

    async def test_api_denies_replay_conflict_and_unbound_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(
                RuntimeSettings(
                    root=Path(tmp),
                    runtime_profile_state="active",
                    work_design_caller_shared_secret=CALLER_SECRET,
                )
            )
            headers = {
                "x-cgg-caller-id": "operator-orchestration-service",
                "x-cgg-caller-secret": CALLER_SECRET,
            }
            first = _payload()
            changed = _payload(context='{"package":"different"}')
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                await client.post(
                    "/v1/context/work-design/projections", json=first, headers=headers
                )
                conflict = await client.post(
                    "/v1/context/work-design/projections", json=changed, headers=headers
                )
                unauthorized = await client.get(
                    "/v1/context/work-design/projections/work-design-991-api-1",
                    headers={
                        "x-cgg-caller-id": "untrusted-caller",
                        "x-cgg-caller-secret": CALLER_SECRET,
                    },
                )

            self.assertEqual(conflict.status_code, 409, conflict.text)
            self.assertEqual(
                conflict.json()["detail"]["code"], "context_projection_replay_conflict"
            )
            self.assertEqual(unauthorized.status_code, 403, unauthorized.text)
            self.assertEqual(
                unauthorized.json()["detail"]["code"], "context_projection_unauthorized"
            )

    async def test_api_validation_failure_does_not_echo_request_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(
                RuntimeSettings(
                    root=Path(tmp),
                    runtime_profile_state="active",
                    work_design_caller_shared_secret=CALLER_SECRET,
                )
            )
            malformed = _payload()
            malformed["unexpected"] = "API_TOKEN=must-not-echo"
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/v1/context/work-design/projections",
                    json=malformed,
                    headers={
                        "x-cgg-caller-id": "operator-orchestration-service",
                        "x-cgg-caller-secret": CALLER_SECRET,
                    },
                )

            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(
                response.json()["detail"]["code"], "context_projection_invalid"
            )
            self.assertNotIn("must-not-echo", response.text)

    async def test_read_validation_failure_does_not_echo_caller_secret(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(
                RuntimeSettings(
                    root=Path(tmp),
                    runtime_profile_state="active",
                    work_design_caller_shared_secret=CALLER_SECRET,
                )
            )
            submitted_secret = "s" * 1_025
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get(
                    "/v1/context/work-design/projections/work-design-991-api-1",
                    headers={
                        "x-cgg-caller-id": "operator-orchestration-service",
                        "x-cgg-caller-secret": submitted_secret,
                    },
                )

            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(
                response.json()["detail"]["code"], "context_projection_invalid"
            )
            self.assertNotIn(submitted_secret, response.text)


if __name__ == "__main__":
    unittest.main()
