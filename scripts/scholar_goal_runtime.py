"""Run a bounded external Scholar over the frozen read-only R2 boundary."""
import json
from pathlib import Path

from prepare_r2 import sha
from r2_query import compile_query, wire
from r3_contract import load_object
from r3_transport import digest_bytes
from run_scholar_slice01 import CORE
from scholar_exchange import paired_tool_response
from scholar_phase01 import ROOT, now, require
from srp_v023 import AUTHOR, CONFIG, Submission23, revise_author

EXCHANGE = CONFIG/"exchange.md"
DEPTH_GUIDANCE = ROOT/"config/scholar/deep-v1/research.md"
DEPTH_EXCHANGE = DEPTH_GUIDANCE.with_name("exchange.md")
KNOWLEDGE_DIR = ROOT/"config/scholar/knowledge-v1"
RESEARCH_TURNS, TOOL_LIMIT, REPAIR_TURNS = 5, 5, 2


def exchange_action(message, stage, catalog, tools, draft=None, *, author_path=AUTHOR):
    raw=message.strip()
    if raw.startswith("```json\n") and raw.endswith("\n```"):
        raw=raw[8:-4]
    require(len(raw.encode())<=65536,"response exceeds 65536 bytes")
    action=load_object(raw)
    kind=action.get("action")
    if stage=="research":
        require(kind in {"tool","ready"},"research accepts tool or ready actions")
        config={"action","tool","args","why"} if kind=="tool" else {"action","why"}
        require(set(action)==config and isinstance(action.get("why"),str) and action["why"].strip(),
                "supply only the action fields and a visible reason")
        if kind=="tool":
            name,args=action["tool"],action["args"]
            require(isinstance(name,str) and name in tools,"tool not in published grant")
            require(isinstance(args,dict),"args must be a JSON object")
            # Validate against the same published contract before dispatch.
            from jsonschema import Draft202012Validator
            invalid=next(Draft202012Validator(tools[name]["args_schema"]).iter_errors(args),None)
            if invalid:
                where="/".join(str(x) for x in invalid.absolute_path) or "args"
                raise ValueError(f"{name} {where}: {invalid.message}")
            if name in {"table","field"}:
                table=catalog["tables"].get(args["table"])
                require(table is not None,"table not in the exploration catalog")
                if name=="field":
                    require(args["column"] in table["fields"],"field not present in that table; inspect table")
            if name=="query":
                require(args.get("metrics") and not args.get("select") and
                        all(".SK_ID_" not in field.upper() for field in args.get("group",[])),
                        "query supports aggregated metrics only; identifiers cannot be grouping keys")
                columns=[*args.get("group",[]),
                         *(metric[1] for metric in args["metrics"] if len(metric)==2),
                         *(condition[0] for condition in args.get("where",[]))]
                unqualified=[name for name in columns if len(name.split("."))!=2 or not all(name.split("."))]
                require(not unqualified,f"query uses exact table.column names; qualify these fields: {unqualified}")
                try:
                    compile_query(args,catalog)
                except ValueError as exc:
                    raise ValueError(f"query cannot compile: {exc}; verify table.column names and permitted metrics") from exc
    elif kind=="submit":
        require(set(action)=={"action","paper"} and isinstance(action["paper"],dict),"submit requires one paper object")
    elif kind=="revise":
        require(stage=="repair" and draft is not None,"revise requires the current rejected draft")
        require(set(action)=={"action","draft","changes"} and type(action["draft"]) is int and
                action["draft"]==draft["attempt"],"revise must target the current rejected draft number")
        action["paper"]=revise_author(draft["paper"],action["changes"],author_path=author_path)
    else:
        raise ValueError("delivery accepts submit; after a rejected draft use revise")
    return action


def modules(brief, *, depth_guidance=False, knowledge=False):
    assets=[("core","研究 Core v1",CORE)]
    if knowledge:
        assets.extend([("research-depth","科研深度 v2",KNOWLEDGE_DIR/"research.md"),
                       ("exchange","科研交換 v5",KNOWLEDGE_DIR/"exchange.md")])
    else:
        if depth_guidance:
            assets.append(("research-depth","科研深度 v1",DEPTH_GUIDANCE))
        assets.append(("exchange","科研交換 v4" if depth_guidance else "研究交換 v2",
                       DEPTH_EXCHANGE if depth_guidance else EXCHANGE))
    return [{"id":key,"label":label,"path":path.relative_to(ROOT).as_posix(),"sha256":sha(path),
             "version":label.rsplit(" ",1)[-1],"text":path.read_text(encoding="utf-8-sig").strip()} for key,label,path in assets]+[
             {"id":"once","label":"當次測試 Brief","version":"run-only v1","sha256":digest_bytes(wire(brief).encode()),"text":brief["instruction"]}]


def execute(scholar, research_id, folder, brief, transport, *, research_turns=RESEARCH_TURNS,
            repair_turns=REPAIR_TURNS, tool_limit=TOOL_LIMIT, depth_guidance=False,
            experiment_lab=None, submission_factory=None, memory_lab=None):
    require(type(research_turns) is int and 1 <= research_turns <= 14, "research_turns must be 1–14")
    require(type(repair_turns) is int and 0 <= repair_turns <= 3, "repair_turns must be 0–3")
    require(type(tool_limit) is int and 0 <= tool_limit <= 12, "tool_limit must be 0–12")
    store=submission_factory(scholar,folder) if submission_factory else Submission23(scholar)
    author_path=store.author_path
    session=scholar.open_session(research_id,mode=transport.mode)
    sid=session["id"]
    r2=scholar.workspace.active[sid]
    folder.mkdir(exist_ok=False,parents=True)
    state={"research_id":research_id,"session_id":sid,"started_at":now(),"configuration":transport.config,
           "brief":brief,"submission_id":None,"mode":transport.mode}
    run_path=folder/"run.json"
    run_path.write_text(wire(state),encoding="utf-8")
    profile=modules(brief,depth_guidance=depth_guidance,knowledge=memory_lab is not None)
    r2.add("scholar23_configuration",modules=profile,author_schema_sha256=sha(author_path),
           limits={"research":research_turns,"tools":tool_limit,"submission":1,"repairs":repair_turns},brief=brief,
           configuration=transport.config,
           memory_sha256=memory_lab.sha256 if memory_lab else None,
           code_versions={p.name:sha(p) for p in (Path(__file__),author_path,author_path.with_name("srp.schema.json"))})
    discovery=scholar.discover(sid)
    tools=discovery["tools"]
    if experiment_lab:
        tools=experiment_lab.published_tools(tools)
    if memory_lab:
        tools = tools | memory_lab.published_tools()
    prefix="\n\n".join("## "+x["label"]+"\n"+x["text"] for x in profile)
    prefix+="\n\n## 授權工具與快照\n"+wire({"tools":tools,"snapshot":session["versions"]["snapshot"]})
    if experiment_lab:
        prefix+="\n\n本次模型比較工具以授權清單為準。探索資料的全體聚合與逐筆開發資料不開放。使用 experiment_catalog 核對固定基準及可選操作。候選最多三次。開發集評估不等於外部或最終驗證。特別授權的 fit_candidate 只能執行契約列出的操作。"
    history=[]
    included=[]
    pending=[]
    stage="research"
    used_research, used_repair, used_tools=0,0,0
    draft=None
    feedback=None
    reason="budget_exhausted"

    def dispatch(name, args):
        if memory_lab and name in memory_lab.published_tools():
            return memory_lab.call(r2,name,args,sid,session["versions"]["snapshot"])
        if experiment_lab:
            return experiment_lab.call(scholar,sid,r2,name,args)
        return scholar.call(sid,name,args)

    def capture(packet):
        item=paired_tool_response(r2.events(),packet["event"],packet["response"])
        history.append(item)
        linked={"event":item["response_event"],"content":item["response"]}
        if "request" in item:
            linked.update(request=item["request"],request_event=item["request_event"])
        included.append(linked)
        pending.append(linked)

    try:
        for name in (("brief","map","memory_catalog") if memory_lab else ("brief","map")):
            capture(dispatch(name,{}))
        turn=0
        while True:
            if stage=="research" and used_research>=research_turns:
                stage="delivery"
            if stage=="repair" and used_repair>=repair_turns:
                break
            turn+=1
            if stage=="research":
                used_research+=1
            elif stage=="repair":
                used_repair+=1
            instruction="請依情境選擇工具或回報 ready。" if stage=="research" else (
                        "請提交 paper。" if draft is None else "請以 revise 修正目前草稿。")
            prompt=prefix+"\n\n## 當前輪次\n"+wire({"stage":stage,"instruction":instruction,
                    "research_left":max(0,research_turns-used_research),"repair_left":max(0,repair_turns-used_repair),
                    "tools_left":max(0,tool_limit-used_tools),
                    "history":history,"draft":draft,"feedback":feedback})
            if stage!="research":
                prompt+="\n\n## paper 契約\n"+wire(json.loads(author_path.read_bytes()))
            packet=r2.add("r3_request",turn=turn,stage=stage,stdin=prompt,sha256=digest_bytes(prompt.encode()),included=included)
            for item in pending:
                r2.delivery(item["event"],item["content"],"submitted" if transport.mode=="model" else "provided")
            response=transport(prompt)
            transport_event=r2.add("r3_transport",packet=packet,result=response)
            if response["status"]!="completed":
                reason=response["status"]
                break
            raw=response["messages"][-1]
            receipt={"packet":packet,"transport":transport_event,"thread":response["thread"],"item":raw["id"],"usage":response["usage"]}
            for item in pending:
                r2.delivery(item["event"],item["content"],"acknowledged" if transport.mode=="model" else "simulated_received",receipt)
            pending.clear()
            try:
                action=exchange_action(raw["text"],stage,r2.catalog,tools,draft,author_path=author_path)
                if action["action"]=="tool" and used_tools>=tool_limit:
                    raise ValueError("tool budget exhausted; use ready or reflect on the evidence already collected")
            except (ValueError,TypeError,KeyError,RecursionError) as exc:
                feedback={"error":str(exc),"stage":stage}
                r2.add("r3_parse",transport=transport_event,status="rejected",stage=stage,error=str(exc))
                if stage=="delivery":
                    stage="repair"
                continue
            kind=action["action"]
            decision=action.get("why")
            r2.add("r3_parse",transport=transport_event,status="accepted",stage=stage,action_type=kind,decision=decision)
            feedback=None
            if decision:
                history.append({"visible_decision":decision})
            if kind=="tool":
                capture(dispatch(action["tool"],action["args"]))
                used_tools+=1
            elif kind=="ready":
                stage="delivery"
            else:
                if kind=="revise":
                    r2.add("scholar23_revision_patch",base_attempt=action["draft"],changes=action["changes"],transport=transport_event)
                result=store.submit(sid,action["paper"])
                if result["submission_id"]:
                    state["submission_id"]=result["submission_id"]
                    reason="submitted"
                    break
                stage="repair"
                draft={"attempt":result["attempt"],"paper":action["paper"]}
                feedback={"issues":result["issues"]}
    except Exception as exc:
        reason="runtime_error"
        r2.add("r3_runtime_error",error=type(exc).__name__,detail=str(exc))
        raise
    finally:
        r2.add("srp02_end",reason=reason,submission_id=state["submission_id"])
        scholar.close_session(sid,interrupted=reason=="runtime_error")
        state.update(reason=reason,closed_at=now(),research_tool_calls=used_tools)
        run_path.write_text(wire(state),encoding="utf-8")
    return state
