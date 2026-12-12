"""Private v0.2.4 research delivery with multi-column views and typed files."""
from hashlib import sha256
from html import escape
import json
from math import isfinite
from pathlib import Path
import re

from jsonschema import Draft202012Validator

from r2_query import wire
from scholar_phase01 import ROOT
from srp_v021 import FORMATS
from srp_v022 import contract_error, csv_result
from srp_v023 import SOURCE_NAMES, SOURCE_TYPES, Submission23, author_sources, schema_issues

CONFIG = ROOT/"config/scholar/deep-v1"
AUTHOR = CONFIG/"author.schema.json"
VERSION = "srp.v0.2.4"
FIT = "fit_candidate"
MAX_SIZE = 8 * 1024 * 1024


def hash_bytes(blob):
    return sha256(blob).hexdigest()


def project_view(view, data):
    if not isinstance(data, dict) or not {"columns","rows","truncated"} <= data.keys():
        raise ValueError("使用有表格資料的查詢或模型比較回應")
    columns = view["dimensions"] + view["metrics"]
    if len(set(columns)) != len(columns) or not set(columns) <= set(data["columns"]):
        raise ValueError("分組與數值欄須互異且採用原始欄名：" + "、".join(data["columns"]))
    if data["truncated"] or not 1 <= len(data["rows"]) <= 40:
        raise ValueError("使用未截斷且有 1 至 40 列的結果")
    order = [data["columns"].index(col) for col in columns]
    rows = [[row[pos] for pos in order] for row in data["rows"]]
    dimensions = len(view["dimensions"])
    if len({tuple(row[:dimensions]) for row in rows}) != len(rows):
        raise ValueError("請加入可區別分組的維度欄")
    if any(type(x) not in (int,float) or not isfinite(x) for row in rows for x in row[dimensions:] if x is not None):
        raise ValueError("數值欄有非數值內容")
    chart = view.get("chart_metric")
    if chart and (chart not in view["metrics"] or not view.get("unit") or len(rows)<2):
        raise ValueError("圖需選一個共用量尺、填單位，且有至少兩組")
    if chart and sum(row[columns.index(chart)] is not None for row in rows)<2:
        raise ValueError("圖至少需要兩個有限數字")
    return {**view,"format":"table_chart.v1","columns":columns,"rows":rows,
            "dimension_count":dimensions,"chart":bool(chart)}


def svg_figure(view):
    metric = view["columns"].index(view["chart_metric"])
    rows = [row for row in view["rows"] if row[metric] is not None]
    minimum = min(0, *(row[metric] for row in rows))
    maximum = max(0, *(row[metric] for row in rows))
    scale = maximum-minimum or 1
    offset = 245
    base = offset + 365*(-minimum/scale)
    title = escape(view["title"])
    unit = escape(view["unit"])
    height = 100+32*len(rows)
    items = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 {height}" role="img" aria-label="{title}">',
             f'<rect width="800" height="{height}" fill="#fcfaf1"/>',
             f'<text x="22" y="30" font-size="20" fill="#20382d">{title}</text>',
             f'<line x1="{base:.2f}" x2="{base:.2f}" y1="45" y2="{height-25}" stroke="#b8c9bc"/>']
    for index, row in enumerate(rows):
        y = 49 + 32*index
        value = row[metric]
        point = offset + 365*((value-minimum)/scale)
        label = escape(" / ".join("缺值" if part is None else str(part) for part in row[:view["dimension_count"]])[:30])
        items.extend([f'<text x="22" y="{y+14}" font-size="13">{label}</text>',
                      f'<rect x="{min(base,point):.2f}" y="{y}" width="{abs(point-base):.2f}" height="19" rx="3" fill="#276551"/>',
                      f'<text x="627" y="{y+14}" font-size="13">{value:.7g} {unit}</text>'])
    return ("".join(items)+"</svg>\n").encode("utf-8")


class Submission24(Submission23):
    version = VERSION
    author_path = AUTHOR
    source_types = SOURCE_TYPES | {FIT:"experiment","experiment_catalog":"metadata"}
    source_names = SOURCE_NAMES | {FIT:"有界開發集模型比較","experiment_catalog":"預先固定試驗協定"}
    evidence_tools = Submission23.evidence_tools | {"experiment":(FIT,), "metadata":Submission23.evidence_tools["metadata"]+("experiment_catalog",)}
    numeric_tools = ("query", FIT)
    formats = FORMATS | {"code":("sql","text/plain"),"model":("txt","text/plain"),"other":("json","application/json")}

    def __init__(self, scholar, folder):
        super().__init__(scholar)
        self.folder = Path(folder)
        self.deep_schema = json.loads(AUTHOR.read_bytes())
        self.package12 = Draft202012Validator(json.loads(AUTHOR.with_name("srp.schema.json").read_bytes()))

    def _artifact_metadata(self,item,view,blob):
        if not view.get("deep"):
            return super()._artifact_metadata(item,view,blob)
        return {**view["manifest"],"provenance":view["provenance"],
                "execution":view["execution"],"scientific_review":"pending_review","method":view["method"],
                "producer":Path(__file__)}

    def _experiment_blob(self, kind, response):
        data=response["data"]
        name=data.get("experiment")
        if response["tool"]!=FIT or not isinstance(name,str) or not re.fullmatch(r"fit-[1-9][0-9]*",name):
            raise ValueError("此類型只收已實際執行的試驗回應")
        root=self.folder/"experiments"/name
        receipt=(root/"experiment.json").read_bytes()
        if hash_bytes(receipt)!=data["receipt_sha256"]:
            raise ValueError("試驗收據驗證失敗")
        info=json.loads(receipt)
        if info.get("status")!="completed":
            raise ValueError("未完成的執行不能宣告模型或正規實驗")
        if kind=="experiment":
            public={k:v for k,v in info.items() if k!="private_verification"}
            return (wire(public)+"\n").encode()
        filename={"code":"program.sql","model":"model.lightgbm.txt"}[kind]
        blob=(root/filename).read_bytes()
        if hash_bytes(blob)!=info["artifacts"][filename]["sha256"]:
            raise ValueError("實體產物的內容與試驗不符")
        return blob

    def _material(self, item, response, body, local_id):
        kind=item["kind"]
        expected={"dataset":{"columns"},"figure":{"view"},"document":{"text"},"other":{"ledger"}}.get(kind,set())
        extras=set(item)-{"kind","event","title","purpose","embed"}
        if extras!=expected:
            missing="、".join(sorted(expected-extras)) or "無"
            unexpected="、".join(sorted(extras-expected)) or "無"
            raise ValueError(f"{kind} 缺少欄位：{missing}。多填欄位：{unexpected}。")
        data=response["data"]
        fields, count = [], 0
        execution="not_applicable"
        if kind in {"code","model","experiment"}:
            blob=self._experiment_blob(kind,response)
            execution="platform_executed"
        elif kind=="dataset":
            fields=item["columns"]
            if not data.get("rows") or data.get("truncated") or not set(fields)<=set(data.get("columns",[])):
                raise ValueError("資料匯出需要未截斷回應及精確的原始欄名")
            blob=csv_result(data,fields)
            count=len(data["rows"])
        elif kind=="figure":
            if item["view"]["event"]!=item["event"] or not item["view"].get("chart_metric"):
                raise ValueError("正式圖須選相同來源事件和要畫的數值欄")
            projection=project_view(item["view"],data)
            blob=svg_figure(projection)
            fields,count=projection["columns"],len(projection["rows"])
        elif kind=="document":
            text=item["text"].strip()
            if len(text)<80 or any(text==body[k].strip() or text in body[k] for k in ("summary","result","method","limits","next")):
                raise ValueError("請交付可單獨使用、具實質內容且不重複正文的技術筆記")
            blob=(text+"\n").encode()
        else:
            ledger=item["ledger"]
            if len(set(x.strip() for x in ledger.values()))!=3 or any(len(x.strip())<8 for x in ledger.values()):
                raise ValueError("請提供不同的觀察、研究決策及能推翻決策的條件")
            blob=(wire(ledger)+"\n").encode()
        if not 0<len(blob)<=MAX_SIZE:
            raise ValueError("檔案大小超出上限")
        content_type={"dataset":"query_result_projection","figure":"chart_rendering"}.get(kind,kind)
        declaration={k:item[k] for k in ("kind","title","purpose","event")}|{"local_id":local_id}
        material={"deep":True,"execution":execution,
                  "method":{"code":"compiled_sql.v1","model":"native_lightgbm_text.v1","experiment":"measured_execution.v1",
                            "dataset":"query_export.csv.v1","figure":"validated_dimensions.svg.v1",
                            "document":"author_technical_note.v1","other":"decision_ledger.v1"}[kind],
                  "manifest":{"fields":fields,"row_count":count,"content_type":content_type},
                  "provenance":{"response_event":item["event"],"snapshot":response["snapshot"],
                                "result_sha256":hash_bytes(wire(data).encode()),"source_refs":response["source_refs"]}}
        return declaration,material,blob

    def _validate(self, body, journal):
        issues=schema_issues(body,self.deep_schema)
        if issues:
            return issues,{},[],{},[]
        original={k:v for k,v in body.items() if k not in {"materials","visuals"}}
        errors,refs,cells,projections,materials=super()._validate(original,journal)
        if errors:
            return errors,refs,cells,projections,materials
        sources=author_sources(journal,self.source_types)
        content=projections["formal_content"]
        evidence_by_event={v["source"]["response_event"]:key for key,v in projections["evidence"].items()}
        for index, visual in enumerate(body.get("visuals",[])):
            ev=evidence_by_event.get(visual["event"])
            try:
                if not ev:
                    raise ValueError("先把視覺來源連到一項研究主張")
                projected=project_view(visual,sources[visual["event"]]["data"])
            except (ValueError,KeyError) as exc:
                errors.append(self._issue("visual",index,str(exc)))
            else:
                key=f"V{index+1}"
                content["visuals"].append({"id":key,**visual})
                projections["visuals"][key]={"id":key,"evidence":ev,**projected}
                content["arm"]["results"].append(f"[{key}]")
        for index, item in enumerate(body.get("materials",[])):
            event=item["event"]
            try:
                if event not in sources:
                    raise ValueError("使用平台已送達的有效事件")
                local_id=f"A{len(materials)+1}"
                material=self._material(item,sources[event],body,local_id)
            except (ValueError,KeyError,OSError) as exc:
                errors.append(self._issue("material",index,str(exc) if not isinstance(exc,OSError) else "找不到可查證的私有實體"))
            else:
                materials.append(material)
                content["artifact_manifest"].append(material[0])
                if item.get("embed"):
                    content["arm"]["results"].append(f"[{local_id}]")
        return errors[:12],refs,cells,projections,materials

    @staticmethod
    def _issue(kind,index,error):
        path="visuals" if kind=="visual" else "materials"
        return contract_error(f"invalid_{kind}",f"/{path}/{index}",error,
                              "保留適合且可回溯的內容，按問題調整選擇。",actual=None,expected="verified source and supported fields")
