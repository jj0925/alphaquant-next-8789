"""Slice 1.1 author validation and atomic private v0.2.1 submission."""
import csv
from decimal import Decimal, ROUND_HALF_UP
import html
import io
import json
from pathlib import Path
import re

from r2_query import wire
from r3_researcher import evidence_before
from scholar_phase01 import ROOT, digest_bytes, new_id, now, require
from prepare_r2 import sha
from srp_v02 import Submission02, R1, issue, schema_issues

CONFIG = ROOT/"config/scholar/v0.2.1"
AUTHOR = CONFIG/"author.schema.json"
VERSION = "srp.v0.2.1"
VISUAL_MARK = re.compile(r"\[(V[1-9][0-9]*)\]")
FORMATS = {"dataset":("csv","text/csv"),"figure":("svg","image/svg+xml"),
           "experiment":("json","application/json"),"document":("txt","text/plain")}


def chart_svg(view):
    """Deterministic safe SVG, rendered from the same validated table values."""
    rows = view["rows"]
    highest = Decimal(100) if view.get("scale")=="percent" else (max(Decimal(r["value"]) for r in rows) or Decimal(1))
    height = 78+38*len(rows)
    title = html.escape(view["title"])
    elements = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 {height}" role="img" aria-label="{title}">',
                f'<rect width="760" height="{height}" fill="#fffefa"/>',
                f'<text x="22" y="30" font-family="sans-serif" font-size="19" fill="#1e2922">{title}</text>']
    for index, row in enumerate(rows):
        y = 51+index*38
        width = float(Decimal(row["value"])/highest)*390
        label = html.escape(row["category"][:26])
        value = html.escape(row["display"]+view["unit"])
        elements += [f'<text x="22" y="{y+15}" font-family="sans-serif" font-size="13">{label}</text>',
                     f'<rect x="180" y="{y}" width="{width:.2f}" height="19" rx="3" fill="#276551"/>',
                     f'<text x="{191+width:.2f}" y="{y+15}" font-family="sans-serif" font-size="13">{value}</text>']
    return ("".join(elements)+"</svg>\n").encode("utf-8")


def spreadsheet_text(value):
    if value.lstrip().startswith(("=","+","-","@")) or value.startswith(("\t","\r","\n")):
        return "'" + value
    return value


def materialize(item, view):
    if item["kind"]=="figure":
        return chart_svg(view)
    if item["kind"]=="experiment":
        return (json.dumps(view,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
    if item["kind"]=="document":
        lines = [item["title"],item["purpose"],view["caption"],""]
        lines += [f"{row['category']}：{row['display']} {view['unit']}" for row in view["rows"]]
        return ("\n".join(lines)+"\n").encode("utf-8")
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    columns = ["category","source_value","computed_value","display_value","unit","source_row"]
    if "source_count" in view["rows"][0]:
        columns.append("source_count")
    writer.writerow(columns)
    for row in view["rows"]:
        fields = [spreadsheet_text(row["category"]),row["raw"],row["value"],row["display"],
                  spreadsheet_text(view["unit"]),row["source_row"]]
        if "source_count" in row:
            fields.append(row["source_count"])
        writer.writerow(fields)
    return out.getvalue().encode("utf-8")


class Submission11(Submission02):
    formats = FORMATS
    version = VERSION
    author_path = AUTHOR
    collect_independent_evidence = False
    evidence_tools = {"query": ("query",)}

    def _artifact_metadata(self,item,view,blob):
        return {"fields":sorted(view["rows"][0]) if item["kind"]=="dataset" else [],
                "provenance":view["provenance"],"method":"validated_visual."+item["kind"],
                "producer":Path(__file__)}

    def _formal_content(self,body,projections):
        return body

    def _check_package(self,package):
        pass

    def __init__(self, scholar, *, acceptance=None):
        super().__init__(scholar)
        self.schema11 = json.loads(AUTHOR.read_bytes())
        self.acceptance = acceptance
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS srp11_artifact(
                id TEXT PRIMARY KEY, submission_id TEXT NOT NULL REFERENCES submission(id),
                payload BLOB NOT NULL
            )
        """)

    def _validate(self, body, journal):
        errors = schema_issues(body,self.schema11)
        if errors:
            return errors,{},[],{},[]
        old = {key:value for key,value in body.items() if key not in {"evidence","visuals"}}
        old["contribution"] = {k:body["contribution"][k] for k in ("primary","secondary","summary")}
        old["claims"] = [{k:v for k,v in c.items() if k!="links"} for c in body["claims"]]
        old["artifact_manifest"] = []
        errors,refs,cells = self._check_author(old,journal)
        if errors and not self.collect_independent_evidence:
            return errors,{},[],{},[]
        by_id,views = {},{}
        blocked={}
        declared_refs={reference["id"] for reference in body["references"]}

        def add(code,path,message,advice):
            errors.append(issue(code,path,message,advice))

        for index,e in enumerate(body["evidence"]):
            key,ref=e["id"],e["ref"]
            src=refs.get(ref)
            expected=self.evidence_tools.get(e["type"],())
            if key in by_id or key in blocked:
                add("duplicate_evidence",f"/evidence/{index}/id",f"{key} 重複。",
                    "為每筆 Evidence 使用唯一身分。")
                continue
            if src is None or src["tool"] not in expected:
                path=f"/evidence/{index}/ref"
                if ref not in declared_refs or src is not None:
                    error=issue("invalid_evidence",path,f"{key} 的來源工具不符合 {e['type']}。",
                                "改指向已送達的相符來源，或改用符合實際回傳的證據類型。")
                    error.update(actual={"ref":ref,"tool":src["tool"] if src else None},
                                 expected={"tools":list(expected)},blocked=[])
                    errors.append(error)
                    blocked[key]=error
                else:
                    # A declared but rejected Reference has already been diagnosed.
                    blocked[key]=None
                continue
            by_id[key]={**e,"source":{"response_event":src["event"],"snapshot":src["snapshot"],
                      "result_sha256":digest_bytes(wire(src["data"]).encode())}}
        linked=set()
        for i,c in enumerate(body["claims"]):
            for j,link in enumerate(c["links"]):
                evidence_id=link["evidence"]
                path=f"/claims/{i}/links/{j}/evidence"
                if evidence_id in blocked:
                    root=blocked[evidence_id]
                    if root is not None:
                        root["blocked"].append(path)
                    continue
                item=by_id.get(evidence_id)
                if not item or item["ref"] not in c["refs"]:
                    add("invalid_evidence_link",path,f"{c['id']} 的證據關係未連到同一來源。","核對 links 和 refs。")
                else:
                    linked.add(item["id"])
            if c["kind"]=="observation" and not c["links"]:
                add("observation_requires_evidence",f"/claims/{i}/links",f"{c['id']} 缺證據。",
                    "連到實際取得的資料或研究來源。")
        used_visuals=[i for lines in body["arm"].values() for line in lines for i in VISUAL_MARK.findall(line)]
        blocked_visuals=set()
        for index,v in enumerate(body["visuals"]):
            key,ev=v["id"],v["evidence"]
            if ev in blocked:
                blocked_visuals.add(key)
                if blocked[ev] is not None:
                    blocked[ev]["blocked"].append(f"/visuals/{index}/evidence")
                continue
            if ev in by_id and by_id[ev]["type"]!="query":
                blocked_visuals.add(key)
                add("invalid_visual_evidence",f"/visuals/{index}/evidence","正文圖表需要可核對的數值查詢。",
                    "選用包含所欲呈現欄位的 query Evidence。")
                continue
            if key in views or ev not in linked or used_visuals.count(key)!=1 or f"[{key}]" not in body["arm"]["results"]:
                add("invalid_visual","/visuals",f"{key} 未有效錨定或沒有連到 Claim 的 Evidence。","在 results 使用單獨段落 [V1] 並指定正確來源。")
                continue
            data=refs[by_id[ev]["ref"]]["data"]
            try:
                cat,metric=(data["columns"].index(v[k]) for k in ("category","metric"))
                limit=data["rows"]
                if data["truncated"] or not 2<=len(limit)<=24 or cat==metric:
                    raise ValueError("invalid comparison")
                if len({row[cat] for row in limit})!=len(limit):
                    raise ValueError("duplicate categories")
                count_col=data["columns"].index("count") if "count" in data["columns"] and v["metric"]!="count" else None
                rows=[]
                for i,row in enumerate(limit):
                    raw=row[metric]
                    if row[cat] is None or type(raw) not in (int,float):
                        raise ValueError("missing category or numeric measure")
                    number=Decimal(str(raw))
                    if v["scale"]=="percent":
                        if not 0<=number<=1 or v["unit"] not in {"%","％"}:
                            raise ValueError("invalid proportion")
                        number*=100
                    if not number.is_finite() or (v["chart"] and number<0):
                        raise ValueError("invalid chart value")
                    display=number.quantize(Decimal(1).scaleb(-v["digits"]),rounding=ROUND_HALF_UP)
                    rows.append({"category":str(row[cat]),"raw":raw,"value":str(number),
                                 "display":str(display),"source_row":i})
                    if count_col is not None:
                        rows[-1]["source_count"]=row[count_col]
            except (KeyError,IndexError,ValueError,ArithmeticError,TypeError):
                add("invalid_visual_data","/visuals",f"{key} 來源、分組欄、數值欄或比例範圍不合法。",
                    "選單一類別欄、數值欄及 2～24 筆完整且類別不重複的結果。")
                continue
            views[key]={**v,"rows":rows,"provenance":by_id[ev]["source"],
                        "rounding":"ROUND_HALF_UP"}
        if set(used_visuals)-views.keys()-blocked_visuals:
            add("unresolved_visual","/arm/results","正文有未解析的圖表標記。","修正或移除該標記。")
        materials=[]
        seen=set()
        for item in body["artifact_manifest"]:
            key=item["local_id"]
            v=views.get(item["visual"])
            if item["visual"] in blocked_visuals:
                continue
            if (key in seen or item["kind"] not in FORMATS or not v or
                (item["kind"]=="figure" and not v["chart"]) or not item["purpose"].strip()):
                add("artifact_unavailable","/artifact_manifest",f"{key} 重複、缺用途或來源，或超出本次可接收的類型。",
                    "選擇可接收類型及驗證過的正文區塊。figure 必須來自 chart=true。")
                continue
            seen.add(key)
            blob=materialize(item,v)
            if not 0<len(blob)<=65536:
                add("artifact_size","/artifact_manifest","產物是空的或太大。","縮小比較範圍。")
            else:
                materials.append((item,v,blob))
        if self.acceptance and (not materials or not any(v["chart"] for v in views.values())):
            add("acceptance_only","/artifact_manifest","本次驗收需有實際產物，以及正文中同源表與圖。","使用真實查詢資料選擇一項有用途的產物。")
        return errors[:12],refs,cells,{"evidence":by_id,"visuals":views},materials

    def submit(self, sid, body, *, controlled_repair=False, supersedes=None):
        require(not controlled_repair,"slice11_no_injected_repair")
        session=self.scholar.session(sid)
        require(session["status"]=="active","session_not_active")
        runtime=self.scholar.workspace.active[sid]
        observed=runtime.events()
        errors,refs,cells,projections,materials=self._validate(body,evidence_before(observed))
        rid=session["research_id"]
        manifest=[]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            previous=self.db.execute("SELECT id,revision FROM submission WHERE research_id=? ORDER BY revision DESC LIMIT 1",(rid,)).fetchone()
            attempt=len(self.drafts(sid))+1
            if supersedes!=(previous["id"] if previous else None):
                errors.append(issue("revision_conflict","/platform/supersedes","提交基底已變更。","核對目前版本。"))
            identity=None
            if not errors:
                identity=new_id()
                payloads=[]
                for item,view,blob in materials:
                    artifact_id=new_id()
                    ext,mime=self.formats[item["kind"]]
                    facts=self._artifact_metadata(item,view,blob)
                    manifest.append({**item,"id":artifact_id,"filename":f"{item['local_id']}.{ext}","mime":mime,
                                    "sha256":digest_bytes(blob),"size":len(blob),"status":"hosted_private",
                                    "session_id":sid,"generation":{"method":facts.pop("method"),
                                   "implementation_sha256":sha(facts.pop("producer")),
                                   "event_boundary":observed[-1]["seq"]},**facts})
                    payloads.append((artifact_id,identity,blob))
                platform={"scholar_id":self.scholar.scholar_id,"research_id":rid,"session_id":sid,
                          "submission_id":identity,"revision":previous["revision"]+1 if previous else 1,
                          "supersedes":supersedes,"submitted_at":now(),"snapshot":session["versions"],
                          "author_schema_sha256":sha(self.author_path),"overview_schema_sha256":sha(R1),
                          "event_boundary":observed[-1]["seq"],"draft_attempt":attempt,
                          "review_status":"pending_review","publication_status":"private"}
                package={"version":self.version,"content":self._formal_content(body,projections),"platform":platform,
                         "evidence":{"references":refs,"verified_cells":cells,**projections},
                         "artifact_manifest":manifest}
                package["payload_sha256"]=digest_bytes(wire(package).encode())
                self._check_package(package)
                self.db.execute("INSERT INTO submission VALUES(?,?,?,?)",(identity,rid,platform["revision"],wire(package)))
                self.db.executemany("INSERT INTO srp11_artifact VALUES(?,?,?)",payloads)
            self.db.execute("INSERT INTO srp02_draft VALUES(?,?,?,?,?,?)",(sid,attempt,now(),wire(body),wire(errors),identity))
        result={"attempt":attempt,"submission_id":identity,"issues":errors,"draft_saved":True}
        runtime.add("srp02_submission",**result, hosted_artifacts=[a["id"] for a in manifest])
        return result

    def read_artifact(self, submission_id, artifact_id):
        submission=self.scholar.submission(submission_id)
        require(submission["version"]==self.version,"not_found")
        metadata=next((m for m in submission["artifact_manifest"] if m["id"]==artifact_id),None)
        require(metadata is not None,"not_found")
        row=self.db.execute("SELECT payload FROM srp11_artifact WHERE id=? AND submission_id=?",(artifact_id,submission_id)).fetchone()
        require(bool(row) and len(row["payload"])==metadata["size"] and
                digest_bytes(row["payload"])==metadata["sha256"],"artifact_integrity_error")
        return metadata,row["payload"]
