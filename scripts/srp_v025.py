"""S v0.2.4 seal with versioned human knowledge and delivered evidence."""
import json

from jsonschema import Draft202012Validator

from me_memory import digest, json_bytes
from scholar_phase01 import ROOT
from srp_v02 import schema_issues
from srp_v022 import contract_error
from srp_v023 import author_sources
from srp_v024 import FIT, Submission24


VERSION = "srp.v0.2.5"
CONFIG = ROOT / "config/scholar/knowledge-v1"
AUTHOR = CONFIG / "author.schema.json"
MEMORY_TOOLS = {"memory_catalog", "memory_open", "memory_read", "memory_search"}


def knowledge_error(path, message, expected):
    return contract_error("human_knowledge", f"/knowledge/{path}", message,
                          "按實際送達的回覆事件及正式主張修正。", actual=None, expected=expected)


def knowledge_projection(author, journal, evidence, research_sources):
    memory = author_sources(journal, MEMORY_TOOLS)
    opened, reads, by_event, versions = {}, [], {}, set()
    searches = []
    for event, response in memory.items():
        data = response["data"]
        versions.add(data["memory_sha256"])
        if response["tool"] == "memory_open":
            ref = data["ref"]
            key = (ref["solution_id"], ref["solution_revision"])
            opened[key] = {"ref": ref, "title": data["title"], "read_event": event, "limitation": data["limitation"],
                           "guide": data["guide"] and {k:data["guide"][k] for k in ("version","sha256")}}
        elif response["tool"] == "memory_read":
            ref = data["ref"]
            key = (ref["solution_id"], ref["solution_revision"])
            if key not in opened:
                continue
            for piece in data["pieces"]:
                rid = {**ref, "piece_id":piece["id"], "piece_revision":piece["revision"]}
                summary = {"ref":rid,"title":piece["title"],"read_event":event,
                           "sha256":digest(json_bytes(piece)),"source_refs":piece["sources"]}
                reads.append(summary)
                by_event[(event, piece["id"])] = (summary, piece)
        elif response["tool"] == "memory_search":
            searches.append({"ref":data["ref"], "read_event":event, "lookup_id":data["lookup_id"],
                             "snapshot_id":data["snapshot_id"], "hits":len(data["hits"])})
    if not by_event or len(versions) != 1:
        return None, [knowledge_error("changes", "需要先讀取至少一個已選方案的拼圖。",
                                      "a delivered memory_open and memory_read")]

    evidence_by_event = {}
    for key, item in evidence.items():
        evidence_by_event.setdefault(item["source"]["response_event"], []).append(key)
    errors, changes, results = [], [], {}
    used = set()
    for index,ch in enumerate(author["changes"]):
        path = f"changes/{index}"
        pieces = []
        for ref in ch["pieces"]:
            event_key = ref["read_event"],ref["piece_id"]
            lookup = by_event.get(event_key)
            if not lookup:
                errors.append(knowledge_error(path+"/pieces","引用需要已送達的拼圖回覆。",
                                              [{"event":ev,"piece_id":pid} for ev,pid in by_event]))
                continue
            summary, piece = lookup
            origin = ref["origin"]
            if not piece.get(origin):
                errors.append(knowledge_error(path+"/pieces","該拼圖沒有指定類型的可用來源。",list(piece)))
                continue
            revision_key = tuple(summary["ref"].values())
            if any(p["ref"] == summary["ref"] for p in pieces):
                errors.append(knowledge_error(path+"/pieces","同一改動內請合併重複拼圖引用。", "distinct versioned pieces"))
                continue
            used.add(revision_key)
            pieces.append({**summary, "origin":origin, "before":piece[origin], "limitation":piece["limitation"]})
        if ch["action"] == "combine" and len(pieces) < 2:
            errors.append(knowledge_error(path+"/pieces","組合至少需要兩個不同拼圖。", "at least two"))
        for event in ch["result_events"]:
            response = research_sources.get(event)
            if not response or event not in evidence_by_event or response["tool"] not in {"query",FIT}:
                errors.append(knowledge_error(path+"/result_events","比較結果須連到主張及已送達的實證工具回覆。",
                                              [ev for ev in evidence_by_event if
                                               research_sources.get(ev,{}).get("tool") in {"query",FIT}]))
                continue
            data = response["data"]
            record = {"event":event,"evidence":evidence_by_event[event],"kind":response["tool"]}
            if response["tool"] == FIT:
                record.update({"scope":"inner_development","metric":"ROC-AUC","rows":data["rows"],
                               "delta":data["delta_auc"],"receipt_sha256":data["receipt_sha256"],
                               "comparison":data["comparison"]})
            else:
                record.update({"scope":"r21_exploration","columns":data["columns"],"rows":data["rows"][:5],
                               "more_rows":bool(data["truncated"] or len(data["rows"])>5)})
            results[event] = record
        changes.append({"action":ch["action"],"pieces":pieces,"method":ch["method"],
                        "reason":ch["reason"],"result_events":list(dict.fromkeys(ch["result_events"]))})
    if errors:
        return None, errors[:12]
    for read in reads:
        read["applied"] = tuple(read["ref"].values()) in used
    return {"memory_sha256":next(iter(versions)),"solutions":list(opened.values()),"reads":reads,
            "changes":changes,"increment":author["increment"],"results":list(results.values()),
            "memory_searches":searches}, []


class Submission25(Submission24):
    version = VERSION
    author_path = AUTHOR

    def __init__(self, scholar, folder):
        super().__init__(scholar, folder)
        self.knowledge_schema = json.loads(AUTHOR.read_bytes())
        self.package12 = Draft202012Validator(json.loads(AUTHOR.with_name("srp.schema.json").read_bytes()))

    def _validate(self, body, journal):
        errors = schema_issues(body, self.knowledge_schema)
        if errors:
            return errors, {}, [], {}, []
        original = {k:v for k,v in body.items() if k != "knowledge"}
        errors, refs, cells, projections, materials = super()._validate(original, journal)
        if errors:
            return errors, refs, cells, projections, materials
        sources = author_sources(journal,self.source_types)
        record, errors = knowledge_projection(body["knowledge"], journal, projections["evidence"], sources)
        if errors:
            return errors, refs, cells, projections, materials
        content = projections["formal_content"]
        content["human_knowledge"] = record
        material_keys = {(item["kind"],item["event"]) for item, _, _ in materials}
        for event, response in sources.items():
            if response["tool"] != FIT:
                continue
            if not any(item["source"]["response_event"]==event for item in projections["evidence"].values()):
                continue
            for kind, title in (("code","特徵 SQL"),("model","模型文字檔"),("experiment","試驗執行收據")):
                if (kind,event) in material_keys:
                    continue
                item = {"kind":kind,"event":event,"title":title,"purpose":"依測量收據供獨立核驗及重放。"}
                try:
                    material = self._material(item,response,body,f"A{len(materials)+1}")
                except (ValueError,KeyError,OSError) as exc:
                    errors.append(knowledge_error("changes","無法核對已引用的試驗附件。",str(exc)))
                else:
                    materials.append(material)
                    content["artifact_manifest"].append(material[0])
        return errors, refs, cells, projections, materials

