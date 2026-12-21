from __future__ import annotations

import shlex
import shutil
import subprocess
from pathlib import Path

from .artifacts.store import TEXT_SUFFIXES, read_text_artifact
from .budgeting.budget import apply_budget
from .classification.classifier import classify_text, summarize_failure
from .hashing.digest import sha256_file
from .ledger.ledger import append_ledger_event
from .normalization.normalize import normalize_text
from .profiles import get_profile
from .projection.projector import collapse_repeated_lines, error_windows
from .workspace import cgg_workspace, ensure_workspace, new_artifact_id, safe_relative, utc_now_iso, write_json
from context_policy import build_default_detector_registry, evaluate_context_admission


class ContextPipeline:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def init_workspace(self) -> dict[str, str]:
        return ensure_workspace(self.root)

    def capture_command(self, command: list[str], *, profile_name: str, budget_tokens: int) -> dict[str, object]:
        self.init_workspace()
        artifact_id = new_artifact_id("run")
        captured_at = utc_now_iso()
        completed = subprocess.run(
            command,
            cwd=self.root,
            text=True,
            capture_output=True,
            check=False,
        )
        command_display = " ".join(shlex.quote(part) for part in command)
        output = "\n".join(
            [
                f"[captured_at] {captured_at}",
                f"[exit_code] {completed.returncode}",
                "",
                "[stdout]",
                completed.stdout,
                "[stderr]",
                completed.stderr,
            ]
        )
        raw_path = cgg_workspace(self.root) / "artifacts" / "raw" / f"{artifact_id}.txt"
        raw_path.write_text(f"$ {command_display}\n{output}", encoding="utf-8")
        # Shell quoting can hide either a split credential or its boundaries.
        # Preserve the original capture, but omit the whole command from every
        # derived view if either representation contains a sensitive value.
        registry = build_default_detector_registry()
        findings = registry.scan(normalize_text(command_display)).findings
        if not findings:
            findings = registry.scan(normalize_text(" ".join(command))).findings
        argv = ["<redacted:command>"] if findings else command
        result = self._project_raw(
            artifact_id=artifact_id,
            raw_path=raw_path,
            captured_at=captured_at,
            source={"type": "command", "command": shlex.join(argv)},
            profile_name=profile_name,
            budget_tokens=budget_tokens,
            exit_code=completed.returncode,
            command_findings=findings,
            command_output=output,
        )
        result["command"] = {"argv": argv, "display": shlex.join(argv), "exit_code": completed.returncode}
        return result

    def pack_path(self, path: Path, *, profile_name: str, budget_tokens: int) -> dict[str, object]:
        self.init_workspace()
        target = path if path.is_absolute() else self.root / path
        artifact_id = new_artifact_id("pack")
        captured_at = utc_now_iso()
        raw_text = read_text_artifact(target)
        raw_path = cgg_workspace(self.root) / "artifacts" / "raw" / f"{artifact_id}.txt"
        raw_path.write_text(raw_text, encoding="utf-8")
        return self._project_raw(
            artifact_id=artifact_id,
            raw_path=raw_path,
            captured_at=captured_at,
            source={"type": "path", "path": str(target.resolve())},
            profile_name=profile_name,
            budget_tokens=budget_tokens,
        )

    def project_artifact(self, artifact_path: Path, *, profile_name: str, budget_tokens: int) -> dict[str, object]:
        self.init_workspace()
        source_path = artifact_path if artifact_path.is_absolute() else self.root / artifact_path
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        artifact_id = new_artifact_id("artifact")
        captured_at = utc_now_iso()
        # Raw locations are referenced by packets. An arbitrary suffix may itself be sensitive.
        suffix = source_path.suffix if source_path.suffix.lower() in TEXT_SUFFIXES else ".txt"
        raw_path = cgg_workspace(self.root) / "artifacts" / "raw" / f"{artifact_id}{suffix}"
        shutil.copy2(source_path, raw_path)
        return self._project_raw(
            artifact_id=artifact_id,
            raw_path=raw_path,
            captured_at=captured_at,
            source={"type": "artifact", "path": str(source_path.resolve())},
            profile_name=profile_name,
            budget_tokens=budget_tokens,
        )

    def project_text(
        self,
        text: str,
        *,
        source_label: str,
        profile_name: str,
        budget_tokens: int,
        source_type: str = "api-text",
    ) -> dict[str, object]:
        self.init_workspace()
        artifact_id = new_artifact_id("artifact")
        captured_at = utc_now_iso()
        raw_path = cgg_workspace(self.root) / "artifacts" / "raw" / f"{artifact_id}.txt"
        raw_path.write_text(text, encoding="utf-8")
        return self._project_raw(
            artifact_id=artifact_id,
            raw_path=raw_path,
            captured_at=captured_at,
            source={"type": source_type, "label": source_label},
            profile_name=profile_name,
            budget_tokens=budget_tokens,
        )

    def _project_raw(
        self,
        *,
        artifact_id: str,
        raw_path: Path,
        captured_at: str,
        source: dict[str, str],
        profile_name: str,
        budget_tokens: int,
        exit_code: int | None = None,
        command_findings: list[dict[str, object]] | None = None,
        command_output: str | None = None,
    ) -> dict[str, object]:
        profile = get_profile(profile_name)
        if command_output is None:
            raw_text = raw_path.read_text(encoding="utf-8", errors="replace")
        else:
            raw_text = f"$ {source['command']}\n{command_output}"
        registry = build_default_detector_registry()
        detected = registry.scan(normalize_text(raw_text))
        detected.findings.extend(command_findings or [])
        redacted_text = detected.redacted_text
        # Scan descriptors independently so a sensitive label alone also reaches policy.
        safe_source = {}
        for key, value in source.items():
            field = registry.scan(normalize_text(value))
            safe_source[key] = "<redacted:source>" if field.finding_count else field.redacted_text
            detected.findings.extend(field.findings)
        source = safe_source
        redaction_report = detected.report()
        suppress = profile.suppress_excerpt_on_findings and bool(redaction_report["finding_count"])
        classification = classify_text(
            redacted_text,
            source_type=source["type"],
            source_label=source.get("command") or source.get("path") or source.get("label") or "",
            exit_code=exit_code,
        )
        collapsed_text, collapse_events = collapse_repeated_lines(redacted_text)
        digest = sha256_file(raw_path)

        if profile.include_error_windows:
            candidate_excerpt = error_windows(collapsed_text, context_lines=profile.context_lines)
        else:
            candidate_excerpt = collapsed_text
        if suppress:
            candidate_excerpt = (
                "Raw context excerpt suppressed by enterprise profile because sensitive indicators were detected. "
                "Use the local redacted artifact, manifest, receipt, and digest for operator-side review."
            )
        safe_excerpt, budget_report = apply_budget(candidate_excerpt, budget_tokens)

        base = cgg_workspace(self.root)
        redacted_path = base / "artifacts" / "redacted" / f"{artifact_id}.txt"
        manifest_path = base / "manifests" / f"{artifact_id}.manifest.json"
        packet_path = base / "packets" / f"{artifact_id}.packet.json"
        receipt_path = base / "receipts" / f"{artifact_id}.receipt.json"
        redaction_report_path = base / "manifests" / f"{artifact_id}.redaction-report.json"

        redacted_path.write_text(collapsed_text, encoding="utf-8")

        failure_summary = summarize_failure(classification, exit_code=exit_code)
        if suppress:
            # Keep counts and line numbers for diagnosis without a second excerpt.
            failure_summary["sample"] = []
            for row in classification["error_like_lines"]:
                row["text"] = "<suppressed>"
            for event in collapse_events:
                event["text"] = "<suppressed>"
        policy_evaluation = evaluate_context_admission(
            profile=profile,
            redaction_report=redaction_report,
        )
        admission_decision = policy_evaluation.admission_decision

        manifest = {
            "schema_version": 1,
            "artifact_id": artifact_id,
            "captured_at": captured_at,
            "source": source,
            "artifact_digest": digest,
            "raw_artifact_path": safe_relative(raw_path, self.root),
            "redacted_artifact_path": safe_relative(redacted_path, self.root),
            "redaction_report_path": safe_relative(redaction_report_path, self.root),
            "packet_path": safe_relative(packet_path, self.root),
            "receipt_path": safe_relative(receipt_path, self.root),
            "classification": classification,
            "profile": profile.name,
            "budget": budget_report,
            "detectors": {
                "sources": redaction_report.get("detector_sources", []),
                "unavailable_integrations": redaction_report.get("unavailable_integrations", []),
            },
            "policy": policy_evaluation.to_dict(),
        }
        packet = {
            "schema_version": 1,
            "purpose": "model-safe context packet",
            "source": source,
            "captured_at": captured_at,
            "artifact_digest": digest,
            "failure_summary": failure_summary,
            "key_relevant_signals": classification["signals"],
            "redactions_applied": redaction_report["findings"],
            "token_output_budget_used": budget_report,
            "budget": budget_report,
            "safe_context_excerpt": safe_excerpt,
            "policy_profile": profile.name,
            "policy_profile_purpose": profile.purpose,
            "admission_decision": admission_decision,
            "context_admission": policy_evaluation.to_dict(),
            "artifact_paths": {
                "raw": safe_relative(raw_path, self.root),
                "redacted": safe_relative(redacted_path, self.root),
                "manifest": safe_relative(manifest_path, self.root),
                "receipt": safe_relative(receipt_path, self.root),
            },
        }
        receipt = {
            "schema_version": 1,
            "artifact_id": artifact_id,
            "what_was_captured": source,
            "what_was_removed_or_redacted": redaction_report["findings"],
            "what_was_included_in_packet": {
                "safe_context_excerpt": True,
                "failure_summary": failure_summary,
                "key_relevant_signals": classification["signals"],
            },
            "what_was_denied_or_suppressed": {
                "raw_projection": admission_decision["raw_projection"],
                "collapse_events": collapse_events,
                "budget_truncated": budget_report["truncated"],
            },
            "full_artifact_location": safe_relative(raw_path, self.root),
            "artifact_digest": digest,
            "policy_profile_decision": admission_decision,
        }
        redaction_report_payload = {
            "schema_version": 1,
            "artifact_id": artifact_id,
            "artifact_digest": digest,
            "report": redaction_report,
        }

        write_json(manifest_path, manifest)
        write_json(packet_path, packet)
        write_json(receipt_path, receipt)
        write_json(redaction_report_path, redaction_report_payload)
        append_ledger_event(
            base / "ledger.jsonl",
            {
                "schema_version": 1,
                "event_type": "context.projected",
                "artifact_id": artifact_id,
                "captured_at": captured_at,
                "artifact_digest": digest,
                "profile": profile.name,
                "packet_path": safe_relative(packet_path, self.root),
                "receipt_path": safe_relative(receipt_path, self.root),
                "raw_projection": admission_decision["raw_projection"],
            },
        )

        return {
            "artifact_id": artifact_id,
            "artifact_digest": digest,
            "manifest_path": safe_relative(manifest_path, self.root),
            "packet_path": safe_relative(packet_path, self.root),
            "receipt_path": safe_relative(receipt_path, self.root),
            "redacted_artifact_path": safe_relative(redacted_path, self.root),
            "raw_artifact_path": safe_relative(raw_path, self.root),
            "redaction_findings": redaction_report["finding_count"],
            "admission_decision": admission_decision,
        }
