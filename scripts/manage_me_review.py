"""Auditable local operator actions for the private governance ledger."""

import argparse
import json
import os
from pathlib import Path

from me_baseline import read_json
from me_governance import DISPOSITIONS, REASONS, Governance
from me_memory import AUDIENCES, load_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("initialize")
    history = commands.add_parser("history")
    history.add_argument("subject_type", choices=["research", "unit"])
    history.add_argument("subject")
    trace = commands.add_parser("trace")
    trace.add_argument("unit")

    decide = commands.add_parser("decide")
    files = decide.add_mutually_exclusive_group(required=True)
    files.add_argument("--snapshot", type=Path)
    files.add_argument("--evidence-baseline", type=Path)
    decide.add_argument("subject")
    decide.add_argument("outcome", choices=sorted(DISPOSITIONS))
    decide.add_argument("--reason-code", required=True, choices=sorted(REASONS))
    decide.add_argument("--reason", required=True)
    decide.add_argument("--assessment-sha256")
    decide.add_argument("--authorization")
    decide.add_argument("--audience", choices=sorted(AUDIENCES), action="append", default=[])
    decide.add_argument("--restriction")
    decide.add_argument("--prior", type=int)

    args = parser.parse_args()
    ledger = Governance(args.ledger, create=args.command == "initialize")
    if args.command == "initialize":
        result = {"initialized": True}
    elif args.command == "history":
        result = ledger.history(args.subject_type, args.subject)
    elif args.command == "trace":
        result = ledger.downstream(args.unit)
    else:
        actor = os.getlogin()
        snapshot = None
        if args.snapshot:
            snapshot = load_snapshot(args.snapshot)
            if not any(unit["id"] == args.subject for unit in snapshot["units"]):
                parser.error("unit is absent from the supplied snapshot")
            subject_type, version = "unit", snapshot["snapshot_id"]
        else:
            case = next((c for c in read_json(args.evidence_baseline)["cases"] if c["case"] == args.subject), None)
            if not case:
                parser.error("research is absent from the verified baseline")
            subject_type, version = "research", case["seal"]
        result = {"decision_id": ledger.decide(
            subject_type=subject_type, subject_id=args.subject, version=version, outcome=args.outcome,
            actor=actor, reason_code=args.reason_code, reason=args.reason, assessment=args.assessment_sha256,
            authorization=args.authorization, audiences=args.audience, restriction=args.restriction,
            snapshot=snapshot, prior=args.prior,
        )}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
