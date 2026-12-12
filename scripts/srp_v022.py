"""Slice 1.2 author projection and private SRP v0.2.2."""
from copy import deepcopy
import csv
import io
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from r2_query import wire
from scholar_phase01 import ROOT,digest_bytes,require
from srp_v02 import MARKER,issue
from srp_v021 import Submission11,VISUAL_MARK,chart_svg,spreadsheet_text

CONFIG=ROOT/"config/scholar/v0.2.2"
AUTHOR=CONFIG/"author.schema.json"
PACKAGE=CONFIG/"srp.schema.json"
VERSION="srp.v0.2.2"


def contract_error(code,path,message,advice,*,actual,expected):
    return {**issue(code,path,message,advice),"actual":actual,"expected":expected}


def query_sources(journal, numeric_tools=("query",)):
    delivered={e["source"] for e in journal if e["kind"]=="delivery" and
               e["status"] in {"acknowledged","simulated_received"}}
    return {e["seq"]:e["response"] for e in journal if e["kind"]=="response" and e["seq"] in delivered and
            e["response"]["tool"] in numeric_tools and "data" in e["response"] and not e["response"].get("error")}


def csv_result(data,columns):
    positions=[data["columns"].index(col) for col in columns]
    buffer=io.StringIO(newline="")
    writer=csv.writer(buffer)
    # Qualified R2 column names are stable and already validated; keep the exact header.
    writer.writerow(columns)
    for row in data["rows"]:
        writer.writerow(spreadsheet_text(row[i]) if isinstance(row[i],str) else row[i] for i in positions)
    return buffer.getvalue().encode("utf-8")


class Submission12(Submission11):
    collect_independent_evidence=True
    version=VERSION
    author_path=AUTHOR

    def __init__(self,scholar):
        super().__init__(scholar)
        self.schema12=Draft202012Validator(json.loads(AUTHOR.read_bytes()))
        self.package12=Draft202012Validator(json.loads(PACKAGE.read_bytes()))

    def _check_package(self,package):
        self.package12.validate(package)

    def _formal_content(self,body,projections):
        return projections.pop("formal_content")

    def _artifact_metadata(self,item,view,blob):
        manifest={**view["manifest"],"provenance":view["provenance"],
                  "execution":"not_applicable","scientific_review":"pending_review"}
        if item["kind"]=="dataset":
            return {**manifest,"method":"query_export.csv.v1","producer":Path(__file__)}
        return {**manifest,"method":"validated_visual.svg.v1","producer":Path(__file__).with_name("srp_v021.py")}

    def _validate(self,body,journal):
        errors=[]
        for error in self.schema12.iter_errors(body):
            location="/"+"/".join(str(k) for k in error.path)
            errors.append(contract_error("schema_invalid",location,error.message,"依作者契約修正此欄。",
                                         actual=repr(error.instance)[:160],expected=error.validator))
            if len(errors)==8:
                break
        if errors:
            return errors,{},[],{},[]

        work=deepcopy(body)
        work["overview"]["lifecycle"]={"evidence":[],"relations":[]}
        query=query_sources(journal,self.numeric_tools)
        references={r["id"]:r for r in work["references"]}
        source_responses={e["seq"]:e["response"] for e in journal if e["kind"]=="response"}
        delivered={e["source"] for e in journal if e["kind"]=="delivery" and
                   e["status"] in {"acknowledged","simulated_received"}}
        invalid_sources=set()
        for index,ref in enumerate(work["references"]):
            expected=source_responses.get(ref["event"],{}).get("source_refs",[]) if ref["event"] in delivered else []
            if ref["source"] not in expected:
                invalid_sources.add(ref["id"])
                errors.append(contract_error("invalid_reference",f"/references/{index}/source","來源必須是一項已送達事件的實際來源。",
                              "從 expected 選一個原字串；多個來源各寫一筆。",actual=ref["source"],expected=expected))
        evidence={e["id"]:e for e in work["evidence"]}
        for n,claim in enumerate(work["claims"]):
            linked={link["evidence"] for link in claim["links"]}
            claim["refs"]=list(dict.fromkeys(evidence[link["evidence"]]["ref"]
                                            for link in claim["links"] if link["evidence"] in evidence))
            for j,cell in enumerate(claim["cells"]):
                ref=references.get(evidence.get(cell["evidence"],{}).get("ref"),{})
                source=query.get(ref.get("event"),{})
                data=source.get("data",{})
                row,col=cell["row"],cell["column"]
                valid=cell["evidence"] in linked and row<len(data.get("rows",[])) and col in data.get("columns",[])
                value=data["rows"][row][data["columns"].index(col)] if valid else None
                if type(value) not in (int,float) and ref.get("id") not in invalid_sources:
                    errors.append(contract_error("invalid_result_cell",f"/claims/{n}/cells/{j}","無法核對指定結果格。",
                                  "確認指定的是本 Claim 的 Evidence，且結果格為數字。",actual=cell,
                                  expected={"columns":data.get("columns",[]),"rows":len(data.get("rows",[]))}))
                cell.clear()
                cell.update({"ref":ref.get("id","R1"),"row":row,"column":col,"value":value})
            # Invalid coordinates already have a precise error. Never pass fabricated values downstream.
            claim["cells"]=[c for c in claim["cells"] if c["value"] is not None]

        authored_markers={marker for lines in work["arm"].values() for line in lines for marker in MARKER.findall(line)}
        # Render author-declared References once, even if no explicit bibliography marker was supplied.
        for ref in work["references"]:
            if ref["id"] not in authored_markers:
                item=f"[{ref['id']}] {ref['label']}"
                tail=work["arm"]["references"]
                if len(tail)<self.schema11["properties"]["arm"]["properties"]["references"]["maxItems"]:
                    tail.append(item)
                else:
                    tail[-1]+=" "+item

        locations={}
        for chapter,lines in work["arm"].items():
            for index,line in enumerate(lines):
                for key in VISUAL_MARK.findall(line):
                    locations.setdefault(key,[]).append((chapter,index,line))
        declared={v["id"] for v in work["visuals"]}
        blocked=set()
        for n,visual in enumerate(work["visuals"]):
            key=visual["id"]
            found=locations.get(key,[])
            if len(found)!=1 or found[0][0]!="results" or found[0][2].strip()!=f"[{key}]" or key in blocked:
                blocked.add(key)
                path=f"/arm/{found[0][0]}/{found[0][1]}" if found else "/arm/results"
                errors.append(contract_error("invalid_visual_anchor",path,f"{key} 的正文錨點無法定位。",
                              "在 results 保留一個獨立段落。相依的附件待此錨點修正。",actual=[x[2][:160] for x in found],
                              expected=f"[{key}]"))
            elif sum(v["id"]==key for v in work["visuals"])>1:
                blocked.add(key)
                errors.append(contract_error("duplicate_visual_id",f"/visuals/{n}/id","圖表 ID 重複。",
                              "每個正文圖表使用唯一 ID。",actual=key,expected="unique visual id"))
            else:
                chapter,index,_=found[0]
                work["arm"][chapter][index]=f"[{key}]"
        for key in locations.keys()-declared:
            blocked.add(key)
            chapter,index,line=locations[key][0]
            errors.append(contract_error("unresolved_visual",f"/arm/{chapter}/{index}","正文引用未宣告的圖表。",
                          "移除標記或宣告同 ID 的圖表。",actual=line[:160],expected=sorted(declared)))

        visual_input=deepcopy(work)
        visual_input["artifact_manifest"]=[]
        visual_input["visuals"]=[v for v in work["visuals"] if v["id"] not in blocked]
        # Isolate failed anchors from the legacy renderer while still validating independent inputs.
        for lines in visual_input["arm"].values():
            for i,line in enumerate(lines):
                if any(key in blocked for key in VISUAL_MARK.findall(line)):
                    lines[i]=VISUAL_MARK.sub(lambda m:m[0] if m[1] not in blocked else "（圖表待定位）",line)
        legacy,refs,cells,projections,_=super()._validate(visual_input,journal)
        materials=[]
        seen=set()
        for i,item in enumerate(body["artifact_manifest"]):
            path=f"/artifact_manifest/{i}"
            kind=item["kind"]
            item_id=item["local_id"]
            if item_id in seen or not item["purpose"].strip():
                errors.append(contract_error("artifact_declaration",path,"產物 ID 重複或缺少用途。",
                              "使用唯一 ID 並說明用途。",actual=item_id,expected="unique ID and non-empty purpose"))
                continue
            seen.add(item_id)
            if kind=="dataset":
                event=item["source_event"]
                response=query.get(event,{})
                data=response.get("data",{})
                columns=item["columns"]
                if not data or not data.get("rows") or data.get("truncated"):
                    errors.append(contract_error("artifact_source",path+"/source_event","此事件無已送達的完整查詢結果。",
                                  "選擇一筆成功且未截斷的查詢；需要時縮小範圍。",actual=event,expected=sorted(query)))
                    continue
                if not set(columns)<=set(data["columns"]):
                    errors.append(contract_error("artifact_columns",path+"/columns","要求的匯出欄不在來源結果中。",
                                  "選用結果中的精確欄名。",actual=columns,expected=data["columns"]))
                    continue
                denominator=item.get("denominator_column")
                if denominator and (denominator not in columns or not all(type(r[data["columns"].index(denominator)]) is int
                                    and r[data["columns"].index(denominator)]>=0 for r in data["rows"])):
                    errors.append(contract_error("artifact_denominator",path+"/denominator_column","分母欄須是匯出的非負整數計數。",
                                  "核對統計定義，選已查到的有效分母欄。",actual=denominator,expected=columns))
                    continue
                blob=csv_result(data,columns)
                header=next(csv.reader(io.StringIO(blob.decode("utf-8"))))
                require(header==columns,"generated_csv_columns_differ")
                view={"provenance":{"response_event":event,"snapshot":response["snapshot"],
                         "result_sha256":digest_bytes(wire(data).encode()),"source_refs":response["source_refs"]},
                      "manifest":{"fields":header,"row_count":len(data["rows"]),"content_type":"query_result_projection",
                         "scope":data["grain"],"column_mapping":{col:col for col in columns},
                         "group_count_column":"count" if "count" in columns else None,
                         "denominator_scope":"author_declared" if denominator else "unspecified"}}
            else:
                if item["visual"] in blocked:
                    continue
                visual=projections.get("visuals",{}).get(item["visual"])
                if not visual or not visual["chart"]:
                    if legacy and item["visual"] in declared:
                        continue
                    errors.append(contract_error("artifact_visual",path+"/visual","SVG 需要可驗證的正文圖表。",
                                  "選擇啟用 chart 的圖表。",actual=item["visual"],
                                  expected=[k for k,v in projections.get("visuals",{}).items() if v["chart"]]))
                    continue
                view={**visual,"manifest":{"fields":[],"row_count":len(visual["rows"]),"content_type":"chart_rendering"}}
                blob=chart_svg(visual)
            if not 0<len(blob)<=65536:
                errors.append(contract_error("artifact_size",path,"匯出內容大小超出限制。",
                              "縮小查詢範圍。",actual=len(blob),expected="1–65536 bytes"))
            else:
                materials.append((item,view,blob))

        for err in legacy:
            if invalid_sources and err["code"] in {"invalid_reference","invalid_arm_block","invalid_claim_refs"}:
                path=err["path"].split("/")[1:]
                index=int(path[-1])
                if path[0]=="references" and work["references"][index]["id"] in invalid_sources:
                    continue
                if path[0]=="arm":
                    line=work["arm"][path[1]][index]
                    unknown=set(MARKER.findall(line))-set(refs)-{c["id"] for c in work["claims"]}
                    if line.strip() and unknown and unknown<=invalid_sources:
                        continue
                if path[0]=="claims":
                    unknown=set(work["claims"][index]["refs"])-set(refs)
                    if unknown and unknown<=invalid_sources:
                        continue
            if err["code"]=="missing_real_observation" and (invalid_sources or
                    any(x["code"]=="invalid_result_cell" for x in errors)):
                continue
            errors.append(err)
        projections["formal_content"]=work
        return errors[:12],refs,cells,projections,materials
