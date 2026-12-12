"""A Luna Medium experimental client using the public exchange contract on a disposable listener."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from r3_transport import CodexTransport
from scholar_external import canonical, format_contract


def dump(path, value):
    path.write_text(canonical(value), encoding="utf-8")


def one_json(value):
    text = value.strip()
    if text.startswith(chr(96) * 3):
        text = "\n".join(text.splitlines()[1:-1])
    return json.loads(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument("--wasm-engine", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    origin = (args.entry / "review-url.txt").read_text().split("#")[0].strip().rstrip("/")
    if not re.fullmatch(r"http://127\.0\.0\.1:\d+", origin) or origin.endswith(":8769"):
        raise ValueError("Use the disposable local research listener for this closed-loop validation.")

    def request(route, body=None, *, human=None, agent=None, method=None, binary=False):
        headers = {"Origin":origin} if body is not None and not agent else {}
        if human:
            headers.update({"X-AlphaQuant-Session":human, "Origin":origin})
        if agent:
            headers["Authorization"] = "Bearer " + agent
        if isinstance(body, bytes):
            headers["Content-Type"] = "application/octet-stream"
        elif body is not None:
            headers["Content-Type"] = "application/json"
            body = canonical(body).encode("utf-8")
        with urlopen(Request(origin + route, data=body, headers=headers, method=method), timeout=60) as response:
            return response.read() if binary else json.load(response)

    transport = CodexTransport(model="gpt-6-luna", effort="medium")
    operator = {"username":"lunalab-"+uuid4().hex[:9], "password":uuid4().hex}
    setup = (args.entry / "human-admin.txt").read_text(encoding="ascii").strip()
    admin = request("/api/h/setup", body={**operator,"bootstrap_code":setup})["session"]
    # The initial invitation uses the same identity, scope and expiry API as the browser.
    ref = {"solution_id":"home-aloan", "solution_revision":1}
    invitation = request("/api/h/research/connections", body={"title":"Luna Medium 母版獨立研究",
                         "hours":24,"local_resources":True,"solutions":[ref]}, human=admin)
    token = invitation["token"]
    discovery = request("/api/s/connect", agent=token)
    contract = request("/api/s/contract", agent=token)
    existing = request("/api/s/knowledge", agent=token)
    solution = request("/api/s/solution?id=home-aloan&revision=1", agent=token)
    demo = solution["demonstrations"][0]
    def resource(name):
        query = urlencode({"id":demo["id"], "revision":demo["revision"], "resource":name})
        return request("/api/s/resource?" + query, agent=token, binary=True)

    guide = resource("guide").decode("utf-8")
    evidence = resource("paired-development-receipt")
    (args.out / "input-receipt.json").write_bytes(evidence)
    input_csv = args.out / "received-development.csv"
    data = resource("paired-development")
    source_receipt = json.loads(evidence)
    if sha256(data).hexdigest() != source_receipt["data_sha256"]:
        raise ValueError("Downloaded development data hash mismatch.")
    input_csv.write_bytes(data)
    dump(args.out / "client.json", {"model":transport.config,"discovery":discovery, "contract":contract,
                                    "resource_sha256":source_receipt["data_sha256"]})

    shared = canonical({"solution":solution["title"], "architecture":solution["analysis"],
                        "human_pieces":[{"id":p["id"],"title":p["title"],"revision":p["revision"],
                                        "summary":p["summary"],"limitation":p["limitation"]} for p in solution["pieces"]],
                        "demonstration":demo, "approved_prior_knowledge":existing, "data":source_receipt})
    prefix = """你是外部 Scholar，研究方向由你決定。閱讀人類方案與 AI 母版，尋找值得實驗的問題。
這次可用母版或其中的任何方法作對照、延伸、質疑或組合。可研究穩健性、失敗條件、重現、方法差異或新策略。性能提升不是硬條件。開發 OOF 結果只能說明同一資料範圍。
請自行撰寫實驗程式。這個本機研究客戶端會在無主機檔案與網路的 JS WebAssembly 裡運行。平台 E 不執行你的程式。
程式需定義 function analyze(csv) 並回傳 JSON 物件，欄位摘要及表格放在 report 中。可選擇傳回 predictions，為唯一可核算目標的 [[label, score], ...] 陣列，最多 246008 筆。只在能正確對照時加 predictions。
csv 無引號，第一列為 fold,label,credit_annuity,external_scores,term_behavior,behavior,goss,xgboost 。分組是由開發申請額度比率及外部評分缺漏粗分，四支分數為同折 OOF。不要假定分組代表個人屬性。可先鎖定比較再計算。不要索取 Holdout 或官方 test。
回傳 JSON 物件，欄位 question、design、code。code 必須完整可執行。所有說明用繁體中文。
"""
    first = prefix + "\n既有繼承指南\n" + guide + "\n證據目錄\n" + shared

    def model(turn, prompt):
        (args.out / f"{turn}-request.txt").write_text(prompt, encoding="utf-8")
        actual = transport(prompt, timeout=420)
        dump(args.out / f"{turn}-transport.json", actual)
        if actual["status"] != "completed":
            raise RuntimeError(f"指定 Luna Medium 未完成：{actual['status']}")
        return one_json(actual["messages"][-1]["text"])

    design = model("01-design", first)
    for attempt in range(1, 4):
        source = args.out / f"experiment-{attempt}.js"
        source.write_text(design["code"], encoding="utf-8")
        result = subprocess.run([str(args.node), str(Path(__file__).with_name("local_scholar_wasm.cjs")),
                                str(args.wasm_engine.resolve()), str(input_csv), str(source)],
                                capture_output=True, timeout=130)
        if not result.returncode:
            break
        (args.out / f"experiment-{attempt}-error.txt").write_bytes(result.stderr)
        if attempt == 3:
            raise RuntimeError("Luna 的研究程式未完成。")
        design = model(f"{attempt+1:02}-repair",
                       first + "\n這是你前一次的研究及實際錯誤。自修並保留原研究目的。\n" +
                       canonical(design) + "\n" + result.stderr.decode("utf-8", errors="replace")[-3000:])
    output = json.loads(result.stdout)
    report = output.get("report", {key:value for key,value in output.items() if key != "predictions"})
    report_file = args.out / "experiment-results.json"
    dump(report_file, {"question":design["question"],"design":design["design"],"report":report,
                       "development_sha256":source_receipt["data_sha256"]})
    files = [
        ("code", source, "code", "Scholar 產生並在獨立研究客戶端執行的程式。"),
        ("results", report_file, "experiment", "實際執行的分析結果與條件。"),
        ("input", args.out / "input-receipt.json", "data", "授權開發資料及上游母版資產版本。"),
    ]
    predictions = output.get("predictions")
    if predictions:
        path = args.out / "predictions.csv"
        with path.open("x", encoding="ascii", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("label", "score"))
            writer.writerows(predictions)
        files.append(("predictions", path, "predictions", "研究者據以計算 AUC 的標籤與分數。"))

    blobs = {ident:path.read_bytes() for ident,path,_,_ in files}
    artifacts = [{"id":ident,"name":path.name,"kind":kind,"purpose":purpose,
                  "bytes":len(blobs[ident]),"sha256":sha256(blobs[ident]).hexdigest()}
                 for ident,path,kind,purpose in files]
    manuscript = model("04-manuscript", """依你實際完成的研究寫正式 SRP。你是作者，明確說明範圍、限制、實驗結果與可繼承的價值。差異須使用實際讀到的人類 Solution 及拼圖版本。所有主張應指向實際附件。沒有可獨立重算的逐筆預測時不用 metric 欄。沒有 Kaggle 或獨立 Holdout 結果。使用繁體中文。輸出單一 JSON 物件，格式為契約中 submit 的 srp。複製完整 artifacts 清單及它的雜湊，勿杜撰附件。
""" + canonical({"contract":format_contract(),"ref":ref,"knowledge":json.loads(shared),"result":json.loads(report_file.read_bytes()),
                 "artifacts":artifacts}))
    draft = {"idempotency_key":"external-luna-v1", "srp":manuscript}
    dump(args.out / "author-srp.json", draft)
    preflight = request("/api/s/preflight", body={"artifacts":[{k:a[k] for k in ("sha256","bytes")} for a in artifacts]}, agent=token)
    if not preflight["allowed"]:
        raise RuntimeError("The sealed research artifacts exceed the available storage allowance.")
    missing = set(preflight["missing"])
    for item in artifacts:
        if item["sha256"] in missing:
            request("/api/s/artifacts/"+item["sha256"], blobs[item["id"]], agent=token, method="PUT")
    from urllib.error import HTTPError
    try:
        receipt = request("/api/s/submissions", body=draft, agent=token)
    except HTTPError as error:
        message = error.read().decode("utf-8", errors="replace")
        draft["srp"] = model("05-repair-srp", "S 退回格式或關聯問題。依實際原稿及證據更正契約，不更改科研結論。只回傳修好的 SRP。\n" +
                             canonical({"draft":draft,"error":message,"contract":contract,"artifacts":artifacts}))
        dump(args.out / "author-srp-revised.json", draft)
        receipt = request("/api/s/submissions", body=draft, agent=token)
    dump(args.out / "submission-receipt.json", receipt)
    revision = receipt["id"]
    print("Sealed Luna Medium submission:", revision, flush=True)
    request("/api/h/research/evaluate?id="+revision, body={}, human=admin)
    dump(args.out / "independent-evaluation-started.json", {"revision":revision,"model":"gpt-6.2-sol","effort":"medium"})
    # Key is written solely to the private rehearsal folder so the browser can inspect the real paper.
    dump(args.out / "rehearsal-reader.json", {"origin":origin,"human_session":admin,"revision":revision})


if __name__ == "__main__":
    main()
