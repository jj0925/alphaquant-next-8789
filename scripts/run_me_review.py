"""Loopback model transport and reproducible paired E execution."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

from me_agent import codex_review_prompt, prepare_packet, run, verify_grant
from me_baseline import read_json
from me_evidence import digest
from me_governance import Governance
from me_memory import load_snapshot
from r3_transport import CodexTransport


MAX_RESPONSE_BYTES = 512 * 1024
SETTINGS = {"temperature": 0, "max_tokens": 8192}


class LocalTransport:
    local_only = True
    protocol = "local_loopback_chat"

    def __init__(self, grant, deadline):
        url = urlsplit(grant["endpoint"])
        if url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port or (
            url.username or url.password or url.query or url.fragment or url.path != "/v1/chat/completions"
        ):
            raise PermissionError("Only the granted direct IPv4 loopback completion endpoint is permitted")
        if grant.get("runtime_no_external_forwarding_attestation") is not True:
            raise PermissionError("Operator must confirm that the local runtime does not forward research")
        self.port = url.port
        self.route = url.path
        self.model = grant["model"]
        self.runtime_id = grant["runtime_id"]
        self.deadline = deadline
        self.reasoning = grant.get("reasoning")
        self.settings = dict(SETTINGS)
        if self.reasoning:
            self.settings["reasoning_effort"] = self.reasoning

    def complete(self, context):
        body = {
            "model": self.model, "stream": False, **self.settings,
            "messages": [
                {"role": "system", "content": context["instructions"]},
                {"role": "user", "content": json.dumps({k: v for k, v in context.items() if k != "instructions"},
                                                       ensure_ascii=False, allow_nan=False)},
            ],
        }
        payload = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
        remaining = (self.deadline - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            raise TimeoutError("Evaluation deadline reached")
        connection = HTTPConnection("127.0.0.1", self.port, timeout=min(75, remaining))
        try:
            connection.request("POST", self.route, body=payload, headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError(f"Local model returned HTTP {response.status}")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        finally:
            connection.close()
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Model response exceeded the supervised transport limit")
        returned = json.loads(raw)
        if not isinstance(returned, dict) or returned.get("model") != self.model:
            raise ValueError("Returned model did not match the operator grant")
        choices = returned.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ValueError("Expected a single model response")
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ValueError("Expected visible response text")
        return {"text": message["content"], "finish_reason": choice.get("finish_reason"),
                "model": returned["model"], "response_id": returned.get("id"), "usage": returned.get("usage"),
                "request_wire_sha256": sha256(payload).hexdigest(),
                "response_wire_sha256": sha256(raw).hexdigest(),
                "request_settings": self.settings}


class CodexReviewTransport:
    """Run isolated, read-only Scholar-style Codex calls under an E-specific grant."""

    local_only = False
    protocol = "codex_cli_readonly"

    def __init__(self, grant, deadline):
        if grant.get("scope") != "codex_private_e_review":
            raise PermissionError("Codex review requires its own research-data grant")
        units = grant.get("codex_memory_unit_ids", [])
        if not isinstance(units, list) or any(not isinstance(unit, str) or not unit for unit in units):
            raise ValueError("Codex Memory scope must enumerate approved unit IDs")
        self.eligible_unit_ids = frozenset(units)
        self.model = grant["model"]
        self.runtime_id = grant["runtime_id"]
        self.reasoning = grant["reasoning"]
        self.deadline = deadline
        self.peer = CodexTransport(model=self.model, effort=self.reasoning)
        self.settings = {"model_requested": self.model, "reasoning_effort_requested": self.reasoning,
                         "cli_version": self.peer.version, "server_model_confirmation": None}

    def complete(self, context):
        remaining = (self.deadline - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            raise TimeoutError("Evaluation deadline reached")
        prompt = codex_review_prompt(context)
        response = self.peer(prompt, timeout=min(180, remaining))
        status = response["status"]
        return {"text": response["messages"][-1]["text"] if status == "completed" else None,
                "model": self.model, "response_id": response["thread"], "usage": response["usage"],
                "transport_status": status, "request_settings": self.settings,
                "request_wire_sha256": sha256(prompt.encode("utf-8")).hexdigest(),
                "cli_receipt": response}


def inspect_corpus(snapshot, ledger, eligible_unit_ids=None):
    ids_by_source = {}
    candidates = {source["id"] for source in snapshot["sources"]
                  if source["selected"] == "selected" and source["rights"] == "cleared"
                  and source["review"] == "approved" and "evolution" in source.get("audiences", [])}
    for unit in snapshot["units"]:
        if eligible_unit_ids is not None and unit["id"] not in eligible_unit_ids:
            continue
        if unit["source"] in candidates and unit["selected"] == "selected" and unit["rights"] == "cleared" \
                and unit["review"] == "approved" and "evolution" in unit.get("audiences", []) \
                and ledger.authorized(snapshot, "evolution", [unit["id"]]):
            ids_by_source.setdefault(unit["source"], []).append(unit["id"])
    return ids_by_source


def write_new(path, content):
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def start(args):
    snapshot = load_snapshot(args.snapshot)
    baseline = read_json(args.baseline)
    ledger = Governance(args.ledger)
    selected = [case for case in baseline["cases"] if not args.case or case["case"] in args.case]
    if not selected or (args.case and set(args.case) != {case["case"] for case in selected}):
        raise ValueError("Only exact baseline case IDs may be selected")
    grant = read_json(args.grant) if args.grant else None
    unit_scope = None
    if grant and grant.get("scope") == "codex_private_e_review":
        unit_scope = grant.get("codex_memory_unit_ids", [])
    usable = inspect_corpus(snapshot, ledger, unit_scope)
    if args.arm in {"paired", "with_memory"} and not usable:
        return {"status": "blocked_no_authorized_memory", "planned_case_count": len(selected),
                "approved_source_count": 0, "model_requests": 0}
    if not args.grant:
        return {"status": "blocked_missing_model_grant", "planned_case_count": len(selected),
                "approved_source_count": len(usable), "model_requests": 0}
    deadline = datetime.fromisoformat(args.deadline)
    if deadline.tzinfo is None:
        raise ValueError("Run deadline needs an explicit time zone")
    if datetime.now(timezone.utc) >= deadline:
        return {"status": "deadline_reached", "planned_case_count": len(selected), "model_requests": 0}
    transport_type = CodexReviewTransport if grant.get("scope") == "codex_private_e_review" else LocalTransport
    transport = transport_type(grant, deadline)
    packets = [prepare_packet(args.archive, case) for case in selected]
    for packet in packets:
        verify_grant(grant, packet, transport, snapshot["snapshot_id"])

    arms = ("without_memory", "with_memory") if args.arm == "paired" else (args.arm,)
    args.output.mkdir(parents=True, exist_ok=False)
    plan = {"version": "me.experiment.v1", "arms": list(arms), "snapshot_id": snapshot["snapshot_id"],
            "model": transport.model, "runtime_id": transport.runtime_id, "settings": transport.settings,
            "transport": transport.protocol,
            "deadline": deadline.isoformat(), "authorized_source_ids": sorted(usable),
            "cases": [{"case": packet["case"], "source_revision": packet["seal"], "input_sha256": digest(packet)}
                      for packet in packets]}
    write_new(args.output / "experiment.json", plan)
    completed = 0
    for index, packet in enumerate(packets):
        # Reverse execution order for every other pair to reduce systematic ordering effects.
        ordered = arms[::-1] if index % 2 else arms
        for arm in ordered:
            if datetime.now(timezone.utc) >= deadline:
                return {"status": "deadline_reached", "completed_reviews": completed}
            if arm == "with_memory" and inspect_corpus(snapshot, ledger, unit_scope) != usable:
                return {"status": "memory_scope_changed", "completed_reviews": completed}
            receipt_path = args.output / (packet["case"] + "." + arm + ".jsonl")
            report = run(packet, mode=arm, snapshot_path=args.snapshot, transport=transport, grant=grant,
                         output=receipt_path, governance=ledger,
                         deadline=deadline)
            completed += int(report is not None)
            if report is None:
                last = json.loads(receipt_path.read_bytes().splitlines()[-1])
                if last.get("reason") in {"quota", "transport_failed", "unexpected_native_item",
                                           "invalid_transport_events", "model_transport_failure"} or (
                    last.get("event") == "model_transport_failure"
                ):
                    return {"status": "transport_stopped", "reason": last.get("reason"),
                            "completed_reviews": completed}
    return {"status": "all_results_logged", "completed_reviews": completed,
            "planned_review_count": len(packets) * len(arms)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "baseline", "snapshot", "ledger", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--grant", type=Path)
    parser.add_argument("--case", action="append")
    parser.add_argument("--arm", choices=["paired", "with_memory", "without_memory"], default="paired")
    parser.add_argument("--deadline", required=True)
    args = parser.parse_args()
    try:
        status = start(args)
    except (PermissionError, ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(2, "Run could not start or continue: " + type(exc).__name__ + "\n")
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    main()
