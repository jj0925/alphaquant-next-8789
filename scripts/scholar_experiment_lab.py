"""A Session-scoped bridge to private, bounded Home Credit experimentation."""
import json
from pathlib import Path

from prepare_r2 import sha
from scholar_development_baseline import RUNS, load_split
from scholar_experiment import compile_experiment, feature_catalog, run_experiment

FIT_LIMIT = 3
FIT = "fit_candidate"
DESCRIBE = "experiment_catalog"
FIT_SCHEMA = {"type":"object", "required":["algorithm", "features", "rounds", "leaves"],
              "additionalProperties":False, "properties":{
                  "algorithm":{"enum":["gradient_boosting","random_forest"]},
                  "features":{"type":"array","minItems":1,"maxItems":24,"items":{"anyOf":[
                      {"type":"string"}, {"type":"object","required":["op","numerator","denominator"],
                                        "additionalProperties":False,"properties":{
                                            "op":{"const":"ratio"},"numerator":{"type":"string"},
                                            "denominator":{"type":"string"}}}]}},
                  "rounds":{"type":"integer","minimum":20,"maximum":180},
                  "leaves":{"type":"integer","minimum":8,"maximum":63}}}


class ExperimentLab:
    def __init__(self, folder):
        self.folder = Path(folder) / "experiments"
        self.protocol, _ = load_split()
        baseline_root = RUNS / "baseline"
        self.baseline = json.loads((baseline_root / "experiment.json").read_bytes())
        verification = json.loads((baseline_root / "verification.json").read_bytes())
        if (self.baseline["protocol"] != self.protocol or verification["status"] != "verified"
                or verification["auc"] != self.baseline["auc"]
                or any(sha(baseline_root/name)!=spec["sha256"] for name,spec in self.baseline["artifacts"].items())):
            raise ValueError("unverified comparison baseline")
        self.used = 0

    def published_tools(self, tools):
        return {k:v for k,v in tools.items() if k not in {"query","table"}} | {
            DESCRIBE: {"description":"Get eligible fields, methods, fixed validation and measured baseline.",
                       "args_schema":{"type":"object","additionalProperties":False}},
            FIT: {"description":"Run a bounded training round. Only aggregate development metrics are returned.",
                  "args_schema":FIT_SCHEMA},
        }

    def call(self, scholar, sid, journal, name, args):
        if name not in {FIT,DESCRIBE}:
            if name not in self.published_tools(scholar.discover(sid)["tools"]):
                raise ValueError("tool outside model-comparison grant")
            return scholar.call(sid,name,args)
        request = journal.add("call", tool=name, args=args)
        snapshot = self.protocol["source_snapshot"]
        response = {"version":1, "snapshot":snapshot, "tool":name,
                    "source_refs":[f"scholar-development/{self.protocol['members_sha256']}"]}
        if name==DESCRIBE:
            if args:
                response["error"]={"code":"unexpected_catalog_arguments"}
            else:
                response["data"] = feature_catalog() | {
                    "baseline":{"roc_auc":self.baseline["auc"],"features":self.baseline["features"],
                                "rounds":self.baseline["rounds"],"leaves":self.baseline["params"]["num_leaves"]},
                    "unit":self.protocol["unit"],"counts":self.protocol["counts"],"fits_left":FIT_LIMIT-self.used,
                    "scope":"Fixed inner development comparison. No individual development records; no external score."}
        else:
            try:
                compile_experiment(args)
            except ValueError as exc:
                response["error"]={"code":"experiment_spec_invalid","message":str(exc)}
            else:
                if self.used>=FIT_LIMIT:
                    response["error"]={"code":"candidate_budget_exhausted"}
                else:
                    self.used+=1
                    label=f"fit-{request}"
                    fit=run_experiment(self.folder/label,args)
                    response["source_refs"].append(f"scholar-experiment/{sid}/{label}")
                    receipt_digest=sha(self.folder/label/"experiment.json")
                    journal.add("experiment_receipt", request=request, experiment=label, status=fit["status"],
                                sha256=receipt_digest)
                    if fit["status"]!="completed":
                        response["error"]={"code":fit["reason"], "fits_left":FIT_LIMIT-self.used}
                    else:
                        response["data"]={"experiment":label, "receipt_sha256":receipt_digest,
                                          "columns":["variant","roc_auc","development_rows"],
                                          "rows":[["baseline",self.baseline["auc"],self.protocol["counts"]["dev"]],
                                                  ["candidate",fit["auc"],self.protocol["counts"]["dev"]]],
                                          "grain":"one row for each model on the same development split",
                                          "truncated":False, "fits_left":FIT_LIMIT-self.used,
                                          "delta_auc":fit["auc"]-self.baseline["auc"],
                                          "comparison":{"protocol":self.protocol["protocol"],
                                                        "source_snapshot":snapshot,
                                                        "split_sha256":self.protocol["members_sha256"],
                                                        "baseline_scope":"fixed_platform_reference",
                                                        "baseline_settings":{"algorithm":self.baseline["params"]["boosting_type"],
                                                                             "rounds":self.baseline["rounds"],
                                                                             "leaves":self.baseline["params"]["num_leaves"]},
                                                        "candidate_settings":{k:args[k] for k in ("algorithm","rounds","leaves")}},
                                          "artifacts":["code","model","experiment"]}
        event=journal.add("response",request=request,response=response)
        return {"session_id":sid,"event":event,"response":response}
