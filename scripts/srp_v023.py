"""Compact author surface with platform-assigned identifiers and factual projections."""
from copy import deepcopy
import json

from jsonschema import Draft202012Validator

from scholar_phase01 import ROOT, require
from srp_v02 import schema_issues
from srp_v022 import Submission12, contract_error

CONFIG = ROOT / "config/scholar/v0.2.3"
AUTHOR = CONFIG / "author.schema.json"
PACKAGE = CONFIG / "srp.schema.json"
VERSION = "srp.v0.2.3"

# Eligibility remains tied to verified R2 delivery, independently of author labels.
SOURCE_TYPES = {"query":"query", "field":"metadata", "table":"metadata",
                "brief":"metadata", "map":"metadata", "gaps":"metadata"}
SOURCE_NAMES = {"query":"聚合查詢", "field":"欄位說明", "table":"資料表結構",
                "brief":"研究簡報", "map":"資料目錄", "gaps":"欄位字典缺口"}


def author_sources(journal, source_types=SOURCE_TYPES):
    results = {e["seq"]:e["response"] for e in journal if e["kind"]=="response"}
    delivered = {e["source"] for e in journal if e["kind"]=="delivery"
                 and e["status"] in {"acknowledged","simulated_received"}
                 and e["source"] in results and e["content"]==results[e["source"]]}
    return {n:r for n,r in results.items() if n in delivered and r["tool"] in source_types
            and r.get("source_refs") and "data" in r and not r.get("error")}


def revise_author(base, changes, *, author_path=AUTHOR):
    updated = deepcopy(base)
    require(isinstance(changes,dict) and changes, "revision_changes_required")
    schema = json.loads(author_path.read_bytes())
    allowed = schema["properties"].keys()
    require(changes.keys() <= allowed, "revision_unknown_author_field")
    for field,value in changes.items():
        if value is None and field not in schema["required"]:
            updated.pop(field,None)
        else:
            updated[field] = deepcopy(value)
    return updated


def visual_issues(visual, data):
    columns, rows = data["columns"], data["rows"]
    errors = []
    for name in ("category","metric"):
        if visual[name] not in columns:
            errors.append(contract_error("visual_column_not_found",f"/visual/{name}","查詢回覆沒有這個欄名。",
                          "使用回覆中的原始欄名。",actual=visual[name],expected=columns))
    if errors:
        return errors
    category, metric = (columns.index(visual[name]) for name in ("category","metric"))
    if data["truncated"] or not 2<=len(rows)<=24:
        errors.append(contract_error("visual_row_range","/visual/event","圖表需要 2～24 筆完整回覆。",
                      "選較小且未截斷的實際結果。",actual={"rows":len(rows),"truncated":data["truncated"]},expected="2–24 complete rows"))
    categories = [row[category] for row in rows]
    if None in categories or len(set(categories))!=len(categories):
        errors.append(contract_error("visual_category_not_unique","/visual/category","各列須有非空且不重複的類別。",
                      "選擇回覆中的單一唯一分組欄。",actual=visual["category"],expected="unique non-null values"))
    if category==metric or any(type(row[metric]) not in (int,float) for row in rows):
        errors.append(contract_error("visual_non_numeric_metric","/visual/metric","數值欄須獨立且每列都是數字。",
                      "選擇同一回覆中的數值欄。",actual=visual["metric"],expected=columns))
    return errors


def authored_package(body, sources, *, source_types=SOURCE_TYPES, source_names=SOURCE_NAMES, numeric_tools=("query",)):
    issues, references, evidence, claims = [], [], [], []
    locators = {}

    def require_source(event, path, kind=None):
        src = sources.get(event)
        if not src or (kind and source_types[src["tool"]]!=kind):
            valid = [n for n,r in sources.items() if not kind or source_types[r["tool"]]==kind]
            issues.append(contract_error("invalid_delivered_source",path,"指定的來源未送達，或來源工具類型不符。",
                          "請選擇對應回覆的事件號。",actual=event,expected=valid))
            return None
        return src

    for i, claim in enumerate(body.get("claims", [])):
        cells, links = [], []
        if claim["kind"]=="observation" and not claim["sources"]:
            issues.append(contract_error("observation_requires_evidence",f"/claims/{i}/sources","此觀察缺少可查證的來源。",
                          "指定已送達結果，或明確標為假說。",actual=[],expected="at least one delivered source"))
        for j, reference in enumerate(claim["sources"]):
            event = reference["event"]
            path = f"/claims/{i}/sources/{j}"
            src = require_source(event,path+"/event")
            if not src:
                continue
            tool = src["tool"]
            if event not in locators:
                rank = len(locators)+1
                ref_id, ev_id = f"R{rank}", f"E{rank}"
                locators[event]=ref_id,ev_id
                name = source_names[tool]
                data = src["data"]
                label = name + (" · "+data["column"] if isinstance(data,dict) and "column" in data else "")
                references.append({"id":ref_id,"label":label,"event":event,"source":src["source_refs"][-1]})
                evidence.append({"id":ev_id,"type":source_types[tool],"ref":ref_id,"name":label,
                                 "question":body["question"],"observation":f"已送達的{name}紀錄。",
                                 "limitation":"平台驗證事件及來源。主張關係由作者指定，科學解讀待 E 審查。"})
            _, ev_id = locators[event]
            links.append({"evidence":ev_id,"relation":reference["role"]})
            for k,cell in enumerate(reference.get("cells",[])):
                data = src["data"]
                if tool not in numeric_tools or cell["column"] not in data["columns"] or cell["row"]>=len(data["rows"]):
                    issues.append(contract_error("invalid_result_cell",f"{path}/cells/{k}","指定結果格不存在。",
                                  "使用查詢的零起算結果列和原始欄名。",actual=cell,
                                  expected={"columns":data.get("columns",[]),"rows":len(data.get("rows",[])) if tool in numeric_tools else 0}))
                elif type(data["rows"][cell["row"]][data["columns"].index(cell["column"])]) not in (int,float):
                    numeric_columns = [name for col,name in enumerate(data["columns"])
                                       if type(data["rows"][cell["row"]][col]) in (int,float)]
                    issues.append(contract_error("non_numeric_result_cell",f"{path}/cells/{k}","精確數值引用只能選數字格。",
                                  "可在文字寫出類別，並由同一列選擇要核對的數值。",
                                  actual=cell,expected={"numeric_columns":numeric_columns}))
                else:
                    cells.append({"evidence":ev_id,**cell})
        claims.append({"id":f"C{i+1}","kind":claim["kind"],"statement":claim["text"],"links":links,"cells":cells})
    if body["kind"]=="preliminary_investigation" and not any(c["kind"]=="observation" for c in claims):
        issues.append(contract_error("observation_required","/claims","前置調查需要至少一項可追溯的實際觀察。",
                      "加上觀察及來源，或選擇提案、研究缺口。",actual=body["kind"],expected="observation"))

    artifacts, visuals = [], []
    dataset = body.get("dataset")
    if dataset and require_source(dataset["event"],"/dataset/event","query"):
        artifacts.append({"local_id":"A1","kind":"dataset","source_event":dataset["event"],
                          "title":dataset["title"],"purpose":dataset["purpose"],"columns":dataset["columns"]})
    visual = body.get("visual")
    visual_src = require_source(visual["event"],"/visual/event","query") if visual else None
    if visual_src:
        diagnostics = visual_issues(visual,visual_src["data"])
        issues.extend(diagnostics)
        mapping = locators.get(visual["event"])
        if not mapping:
            issues.append(contract_error("visual_source_not_used","/visual/event","圖表來源沒有配對的主張。",
                          "指出本圖表所支持或限制的主張並引用同一回覆。",actual=visual["event"],expected=list(locators)))
        elif not diagnostics:
            visuals.append({"id":"V1","evidence":mapping[1],"title":visual["title"],"caption":visual["caption"],
                            "category":visual["category"],"metric":visual["metric"],"chart":visual["chart"],
                            "unit":visual["unit"],"scale":"identity","digits":4,
                            "category_label":visual["category"],"metric_label":visual["metric"]})
    hypothesis=body.get("hypothesis")
    output = {
        "title":body["title"],
        "overview":{"positioning":{"primary_area":body["area"],"secondary_areas":[],"classification_note":None,
                                   "subject":body["subject"],"question":body["question"],"motivation":body["summary"]},
                    "content":{"deliverable_type":body["kind"],"direction":{"kind":"hypothesis" if hypothesis else "exploration",
                               "text":hypothesis or body["question"]},"executed":[body["method"]],"next_approach":body["next"],
                               "value":body["summary"],"summary":body["summary"],"limitations":[body["limits"]],
                               "stop_reason":body["limits"]}},
        "arm":{"abstract":[body["summary"]],"background":[body["subject"]],"hypothesis_value":[hypothesis or body["question"]],
               "methods":[body["method"]],"results":[body["result"]]+
               ([" ".join("["+c["id"]+"]" for c in claims)] if claims else [])+(["[V1]"] if visuals else []),
               "discussion_limits":[body["limits"]],"conclusion":[body["next"]],"references":[
                   " ".join("["+r["id"]+"]" for r in references) if references else "本交付未引用外部資料。"]},
        "contribution":{"primary":body["tag"],"secondary":[],"summary":body["summary"],"short_label":None,"topics":[]},
        "claims":claims,"references":references,"evidence":evidence,"visuals":visuals,"artifact_manifest":artifacts
    }
    return output,issues


class Submission23(Submission12):
    version = VERSION
    author_path = AUTHOR
    require_numeric_observation = False
    source_types = SOURCE_TYPES
    source_names = SOURCE_NAMES
    evidence_tools = {"query":("query",),"metadata":("field","table","brief","map","gaps")}

    def __init__(self, scholar):
        super().__init__(scholar)
        self.compact_schema = json.loads(AUTHOR.read_bytes())
        self.package12 = Draft202012Validator(json.loads(PACKAGE.read_bytes()))
        self.schema11["properties"]["evidence"]["items"]["properties"]["type"]["enum"] = list(self.evidence_tools)
        self.schema12.schema["properties"]["evidence"]["items"]["properties"]["type"]["enum"] = list(self.evidence_tools)
        for schema in (self.author_schema,self.schema11,self.schema12.schema):
            for key in ("claims","references","evidence"):
                if key in schema["properties"]:
                    schema["properties"][key].pop("minItems",None)

    def _validate(self, body, journal):
        issues = schema_issues(body,self.compact_schema)
        if issues:
            return issues,{},[],{},[]
        expanded, issues = authored_package(body,author_sources(journal,self.source_types),
                                          source_types=self.source_types,source_names=self.source_names,
                                          numeric_tools=self.numeric_tools)
        errors, refs, cells, projections, artifacts = super()._validate(expanded,journal)
        invalid_sources = {error["path"].split("/sources/")[0]+"/links" for error in issues
                           if error["code"]=="invalid_delivered_source" and error["path"].startswith("/claims/")}
        independent = [error for error in errors if error["code"]!="unresolved_visual" and
                       (error["code"]!="observation_requires_evidence" or error["path"] not in invalid_sources)]
        return [*issues,*independent][:12], refs, cells, projections, artifacts
