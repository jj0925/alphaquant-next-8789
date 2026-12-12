"""Run five independent Luna Medium trials on the experimental 8769 research stack."""
import argparse
import json
from pathlib import Path
import sys

from r2_query import wire
from r3_transport import CodexTransport
from scholar_experiment_lab import ExperimentLab
from scholar_goal_runtime import execute
from scholar_memory_lab import MemoryLab, freeze_memory
from scholar_phase01 import ROOT, Workspace
from srp_v025 import CONFIG, VERSION, Submission25


RUNS = ROOT / "runs/scholar-knowledge-v024"
STRATEGIES = {
    "reproduce": ("方法重現", "從所選人類知識找一段可被獨立重現的機制。用可核對的本機比較說明重現程度，以及哪些細節仍未知。", True),
    "improve": ("方法改進", "從所選人類知識找可檢驗的改進。自主定義對照並實測，保留有效反例或無改善。", True),
    "combine": ("知識組合", "考慮哪些已讀方法互補。自行設計可比較的組合或消融，並根據實測判斷互補性。", True),
    "challenge": ("質疑與驗證", "對人類知識中容易被忽略的假設、適用條件或推論尋找反證或驗證。先決定何種證據能改變判斷。", False),
    "explore": ("自由探索", "依目前方案、可讀知識和工具自行發現具研究價值的問題及驗證方式。", False),
}


def principal(case):
    return ("scholar-knowledge-v024", case)


def run(directory, case, transport):
    label, brief, modeling = STRATEGIES[case]
    folder = directory / case
    if folder.exists() or not (directory / "knowledge.json").is_file():
        raise ValueError("Trial folder already exists or the M snapshot has not been prepared")
    memory = MemoryLab(directory)
    # Workspace is private to this identity and folder. It cannot retrieve the other Sessions.
    folder.mkdir()
    work = folder / "workspace.sqlite3"
    files = folder / "research"
    lab = ExperimentLab(files) if modeling else None
    with Workspace(work) as workspace:
        workspace.provision(*principal(case))
        scholar = workspace.for_principal(*principal(case))
        rid = scholar.create_research(label)["id"]
        params = {"case":case,"label":label,"instruction":brief,"once":True,
                  "stage":"scholar-knowledge-v1","memory_sha256":memory.sha256}
        try:
            return execute(scholar,rid,files,params,transport,research_turns=14,tool_limit=12,
                           repair_turns=3,experiment_lab=lab,submission_factory=Submission25,memory_lab=memory)
        finally:
            run_file = files / "run.json"
            if run_file.is_file():
                state = json.loads(run_file.read_bytes())
                sid = state["session_id"]
                (files/"model-replay.json").write_text(wire(scholar.session_events(sid)),encoding="utf-8")
                (files/"draft-history.json").write_text(wire(Submission25(scholar,files).drafts(sid)),encoding="utf-8")
                if state.get("submission_id"):
                    final = scholar.submission(state["submission_id"])
                    target = files / f"revision-{VERSION.removeprefix('srp.')}.json"
                    target.write_text(wire(final),encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,default=RUNS)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare",action="store_true")
    group.add_argument("--case",choices=STRATEGIES)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if not directory.is_relative_to((ROOT/"runs").resolve()):
        parser.error("Write experiments only under the 8769 worktree's runs directory")
    if args.prepare:
        directory.mkdir(parents=True,exist_ok=False)
        freeze_memory(directory,CONFIG/"memory-grant.json",ROOT/"runs/me/governance.sqlite3")
        print("Prepared isolated 8769 M snapshot")
        return 0
    transport = CodexTransport(model="gpt-6-luna",effort="medium")
    result = run(directory,args.case,transport)
    print(wire(result),flush=True)
    return int(not result["submission_id"])


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

