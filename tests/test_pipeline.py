from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from context_core.pipeline import ContextPipeline
from context_core.redaction.detectors import redact_text


class ContextPipelineTests(unittest.TestCase):
    def test_init_creates_local_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = ContextPipeline(Path(tmp)).init_workspace()
            self.assertTrue(Path(result["workspace_path"]).is_dir())
            self.assertTrue((Path(tmp) / ".cgg" / "artifacts" / "raw").is_dir())
            self.assertTrue((Path(tmp) / ".cgg" / "ledger.jsonl").is_file())

    def test_redaction_masks_secret_like_values(self) -> None:
        redacted, report = redact_text("API_TOKEN=abc1234567890\nBearer abcdefghijklmnopqrstuvwxyz\n10.1.2.3\n")
        self.assertIn("API_TOKEN=<redacted:secret-env-var>", redacted)
        self.assertIn("Bearer <redacted:bearer-token>", redacted)
        self.assertIn("<redacted:private-ip>", redacted)
        self.assertGreaterEqual(report["finding_count"], 3)
        for original in ("abc1234567890", "abcdefghijklmnopqrstuvwxyz", "10.1.2.3"):
            with self.subTest(original=original):
                self.assertNotIn(original, redacted)
                self.assertNotIn(original, json.dumps(report))

    def test_capture_command_generates_artifacts_packet_receipt_and_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pipeline = ContextPipeline(root)
            result = pipeline.capture_command(
                [
                    sys.executable,
                    "-c",
                    "import sys; print('hello'); print('ERROR: bad token API_TOKEN=secret-value', file=sys.stderr); sys.exit(2)",
                ],
                profile_name="developer",
                budget_tokens=200,
            )

            self.assertEqual(result["command"]["exit_code"], 2)
            packet = json.loads((root / result["packet_path"]).read_text(encoding="utf-8"))
            receipt = json.loads((root / result["receipt_path"]).read_text(encoding="utf-8"))
            manifest = json.loads((root / result["manifest_path"]).read_text(encoding="utf-8"))
            ledger_lines = (root / ".cgg" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()

            self.assertEqual(packet["purpose"], "model-safe context packet")
            self.assertTrue(packet["failure_summary"]["detected"])
            self.assertEqual(packet["admission_decision"]["raw_projection"], "denied")
            self.assertIn("<redacted:secret-env-var>", packet["safe_context_excerpt"])
            self.assertNotIn("secret-value", json.dumps([packet, receipt, manifest, result]))
            self.assertTrue(packet["failure_summary"]["sample"])
            redacted = (root / result["redacted_artifact_path"]).read_text(encoding="utf-8")
            self.assertNotIn("secret-value", redacted)
            self.assertEqual(receipt["artifact_digest"], result["artifact_digest"])
            self.assertEqual(manifest["artifact_digest"], result["artifact_digest"])
            self.assertEqual(len(ledger_lines), 1)

    def test_command_result_does_not_reassemble_a_masked_bearer_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            token = "exampleDummyValueOnly1234567890"
            result = ContextPipeline(Path(tmp)).capture_command(
                [sys.executable, "-c", "pass", "Bearer", token],
                profile_name="developer",
                budget_tokens=200,
            )
            self.assertEqual(result["command"]["exit_code"], 0)
            self.assertNotIn(token, json.dumps(result["command"]))

    def test_sensitive_command_boundaries_preserve_only_the_raw_copy(self) -> None:
        secret = "demo marker 2026"
        for args in ([f'API_TOKEN="{secret}"'], [f"API_TOKEN={secret}"],
                     ["API_TOKEN=", secret], ["--token", secret], ["--api-key", secret]):
            with self.subTest(option=args[0]), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                result = ContextPipeline(root).capture_command(
                    [sys.executable, "-c", "pass", *args], profile_name="developer", budget_tokens=200,
                )
                raw = (root / result["raw_artifact_path"]).read_bytes()
                self.assertIn(secret.encode(), raw)
                self.assertEqual(result["artifact_digest"], "sha256:" + hashlib.sha256(raw).hexdigest())
                self.assertEqual(result["command"]["argv"], ["<redacted:command>"])
                self.assertNotIn("marker 2026", json.dumps(result))
                for name in ("redacted_artifact", "packet", "manifest", "receipt"):
                    self.assertNotIn("marker 2026", (root / result[f"{name}_path"]).read_text())
                packet = json.loads((root / result["packet_path"]).read_text())
                self.assertEqual(packet["admission_decision"]["raw_projection"], "denied")

    def test_cli_inspection_refuses_unsafe_historical_sample(self) -> None:
        from cgg_cli.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "saved.json"
            path.write_text(json.dumps({"sample": [{"text": 'PASSWORD="demo marker"'}]}))
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = main(["inspect", "--packet", str(path), "--json"])
            self.assertEqual(status, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("fresh projection", err.getvalue())
            self.assertNotIn("marker", err.getvalue())

    def test_safe_command_retains_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            command = [sys.executable, "-c", "pass", "normal argument"]
            result = ContextPipeline(Path(tmp)).capture_command(command, profile_name="casual", budget_tokens=200)
            self.assertEqual(result["command"]["argv"], command)

    def test_quoted_fields_mask_the_whole_value_without_losing_the_next_field(self) -> None:
        for text in ('API_TOKEN="demo marker" ok', "PASSWORD='demo marker' ok",
                     r'{"secret":"demo \"marker\"","status":"ok"}', '--token "demo marker" ok'):
            with self.subTest(text=text):
                masked, report = redact_text(text)
                self.assertGreater(report["finding_count"], 0)
                self.assertNotIn("demo", masked)
                self.assertNotIn("marker", masked)
                self.assertIn("ok", masked)

    def test_pack_directory_collapses_repeated_logs_and_budgets_excerpt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / "logs"
            logs.mkdir()
            (logs / "app.log").write_text(("same line\n" * 12) + "fatal failure\n", encoding="utf-8")
            result = ContextPipeline(root).pack_path(logs, profile_name="developer", budget_tokens=20)
            packet = json.loads((root / result["packet_path"]).read_text(encoding="utf-8"))
            redacted_text = (root / result["redacted_artifact_path"]).read_text(encoding="utf-8")

            self.assertIn("fatal failure", packet["safe_context_excerpt"])
            self.assertIn("[CGG collapsed", redacted_text)
            self.assertLessEqual(packet["budget"]["estimated_tokens"], 25)

    def test_project_existing_artifact_preserves_raw_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "raw-output.txt"
            original = b"Traceback: failed\r\nAPI_TOKEN=example-private-value\r\n"
            source.write_bytes(original)
            result = ContextPipeline(root).project_artifact(source, profile_name="enterprise", budget_tokens=100)

            raw = root / result["raw_artifact_path"]
            self.assertFalse(raw.samefile(source))
            self.assertEqual(raw.read_bytes(), original)
            self.assertEqual(source.read_bytes(), original)
            packet = json.loads((root / result["packet_path"]).read_text(encoding="utf-8"))
            self.assertIn("suppressed", packet["safe_context_excerpt"])
            self.assertNotIn("example-private-value", json.dumps(packet))
            self.assertTrue((root / result["receipt_path"]).is_file())

    def test_sensitive_source_alone_reaches_policy_and_never_leaks_through_the_artifact_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "logs.API_TOKEN=example-sensitive-suffix"
            source.write_text("ordinary content", encoding="utf-8")
            result = ContextPipeline(root).project_artifact(source, profile_name="enterprise", budget_tokens=100)
            packet, manifest, receipt = [
                json.loads((root / result[key]).read_text(encoding="utf-8"))
                for key in ("packet_path", "manifest_path", "receipt_path")
            ]
            self.assertEqual(packet["admission_decision"]["raw_projection"], "denied")
            self.assertNotIn("example-sensitive-suffix", json.dumps([packet, manifest, receipt, result]))
            self.assertEqual((root / result["raw_artifact_path"]).read_bytes(), source.read_bytes())

    def test_sensitive_error_samples_follow_the_selected_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for profile in ("casual", "developer", "enterprise"):
                with self.subTest(profile=profile):
                    result = ContextPipeline(root).project_text(
                        "ERROR status API_TOKEN=example-sensitive-log\n" * 9,
                        source_label="API_TOKEN=example-sensitive-label",
                        profile_name=profile,
                        budget_tokens=200,
                    )
                    packet, manifest, receipt = [
                        json.loads((root / result[key]).read_text(encoding="utf-8"))
                        for key in ("packet_path", "manifest_path", "receipt_path")
                    ]
                    self.assertNotIn("example-sensitive-", json.dumps([packet, manifest, receipt, result]))
                    summary = packet["failure_summary"]
                    self.assertTrue(summary["detected"])
                    self.assertEqual(summary["error_like_line_count"], 9)
                    if profile == "enterprise":
                        self.assertEqual(summary["sample"], [])
                        self.assertNotIn("ERROR status", json.dumps([packet, manifest, receipt]))
                    else:
                        self.assertIn("<redacted:secret-env-var>", summary["sample"][0]["text"])


if __name__ == "__main__":
    unittest.main()
