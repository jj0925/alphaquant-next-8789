"""E rubric and validation of a review against its actual delivered citations."""

RUBRIC_VERSION = "me-rubric.v0.1-candidate"
RUBRIC = {
    "question_value": (
        "說明問題與資料或用途脫節", "說明問題的用途，但既有不確定性很少",
        "指出值得釐清的不確定性及其影響", "具體說明可能改變哪項研究決策，並給出形成該問題的證據"),
    "focus": (
        "問題與方法或結論不相符", "主要問題可辨識，範圍邊界仍不清楚",
        "單一核心問題，範圍與比較對象明確", "核心問題與證據需求明確，次要問題及適用邊界均有交代"),
    "method": (
        "方法存在可定位的實質錯誤", "有方法輪廓，重要分母、對照或切分缺失",
        "主要方法符合研究目的，並交代適用條件", "關鍵對照與替代方法均有理由，並可按原文再驗"),
    "depth": (
        "只有斷言或摘要", "有具體觀察，替代解釋缺乏檢查",
        "解釋關鍵觀察並辨識混雜與限制", "針對重要替代解釋提供區辨證據或可執行的檢驗"),
    "evidence": (
        "主要證據與可核對內容相矛盾", "有部分證據，對主要判斷仍有具體缺口",
        "主要已執行觀察有合適且可定位的證據", "主要觀察有可追溯、適切且互相補充的證據，重要限制清楚"),
    "knowledge_increment": (
        "證據顯示沿用舊結論且無新增資訊", "整理或澄清已知內容",
        "增加實質證據、可檢驗問題或新適用條件", "指出重要的新證據、互相矛盾的條件或會改變後續決策的發現"),
    "novelty": (
        "在已查可比先例中只改寫既有研究", "可比先例中有小幅觀點或實作差異",
        "在已查範圍內有具體方法或角度差異", "具體新方法或研究視角有清楚可核對的先例比較和範圍限制"),
    "conclusion": (
        "主要結論與證據範圍衝突", "若干重要結論依賴未交代前提",
        "主要結論符合現有證據，已說明主要限制", "觀察、推論與假設明確區分，結論亦說明反例和遷移限制"),
    "reproducibility": (
        "關鍵證據或步驟缺失且無法核查", "能核查部分主張或重做部分程序",
        "主要步驟、資料範圍、版本及證據可重查", "另一人可以按腳本或清楚協定復核關鍵步驟，並看見未能重現的範圍"),
    "extension": (
        "未提供有內容的後續問題", "指出方向，欠缺可檢驗的下一步",
        "提出能執行且範圍明確的後續檢驗", "後續檢驗可分辨多種解釋，並交代對照、成功條件與風險"),
    "delivery": (
        "主要研究內容或附件無法定位", "有可讀研究內容，數處關鍵引用不清",
        "內容、限制和主要引用可讀可查", "各主要結論均可依原文與材料回查，缺件及適用條件清楚"),
}
NON_SCORE = {"not_applicable", "insufficient_evidence", "not_executed", "unassessable"}
SUPPORT = {"supported", "contradicted", "undetermined"}
GRADES = {
    "A": "同一研究範圍內可核對的直接證據，適當分母與粒度，且已獨立檢查關鍵數值或來源",
    "B": "直接證據可定位，但外推、分母、重跑或比較仍有限",
    "C": "間接、初步或部分證據，重要替代解釋仍未排除",
}
RELATIONS = {
    "duplicate", "method_reuse", "independent_replication", "method_extension",
    "new_evidence", "new_condition", "conflict", "no_precedent_in_retrieved_scope",
    "undetermined",
}
SECTIONS = {
    "summary", "research_type", "contribution", "memory_comparison", "duplication", "depth",
    "strengths", "major_defects", "minor_issues", "knowledge_increment", "revision_requests",
    "retainable_knowledge", "human_review_recommendation",
}


def catalog():
    return {"version": RUBRIC_VERSION, "dimensions": {key: dict(enumerate(levels))
                                                       for key, levels in RUBRIC.items()},
            "evidence_grades": GRADES, "non_score_status": sorted(NON_SCORE),
            "scientific_support": sorted(SUPPORT), "comparison_relations": sorted(RELATIONS)}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_review(review, packet, delivered_memory):
    """Validate evidence addressability and score contract. Semantic review remains separate."""
    errors = []
    claims = {item["id"] for item in packet["claims"]}
    evidence = set(packet["evidence"])
    sections = set(packet["paper"])
    sources = {item["id"]: item["source"] for item in delivered_memory}

    def fail(path, detail):
        errors.append({"path": path, "detail": detail})

    def citations(record, path, description_required=False):
        links = record.get("citations")
        if not isinstance(links, list):
            fail(path, "citations must be a list")
            return
        if description_required and not links:
            fail(path, "a scored or decided item requires a located citation")
        for link in links:
            if not isinstance(link, dict):
                fail(path, "citation must be an object")
                continue
            bucket, identity = link.get("type"), link.get("id")
            if not isinstance(identity, str) or not (
                bucket == "claim" and identity in claims
                or bucket == "evidence" and identity in evidence
                or bucket == "paper_section" and identity in sections
                or bucket == "memory" and identity in sources and link.get("source") == sources[identity]
            ):
                fail(path, "citation was not present in the delivered context")

    if not isinstance(review, dict):
        return [{"path": "/", "detail": "review must be an object"}]
    if set(review) != {"case_seal", "rubric_version", "scores", "claims", "report", "comparison_relations"}:
        fail("/", "review fields do not match the contract")
    if review.get("case_seal") != packet["seal"] or review.get("rubric_version") != RUBRIC_VERSION:
        fail("/", "review identifiers do not match the input")

    scored = review.get("scores")
    if not isinstance(scored, dict) or set(scored) != set(RUBRIC):
        fail("/scores", "exactly one record per dimension is required")
    else:
        for dimension, entry in scored.items():
            path = "/scores/" + dimension
            if not isinstance(entry, dict):
                fail(path, "score must be an object")
                continue
            score = entry.get("score")
            status = entry.get("status")
            if status == "scored":
                if type(score) is not int or not 0 <= score <= 3:
                    fail(path, "score must be an integer from 0 to 3")
            elif score is not None or not isinstance(status, str) or status not in NON_SCORE:
                fail(path, "unscored dimension requires null score and a recognized status")
            if not all(nonempty(entry.get(key)) for key in ("reason", "uncertainty")):
                fail(path, "reason and uncertainty are both required")
            citations(entry, path, status == "scored")
    judgments = review.get("claims")
    if not isinstance(judgments, dict) or set(judgments) != claims:
        fail("/claims", "exactly one judgment per original author claim is required")
    else:
        for identity, record in judgments.items():
            path = "/claims/" + identity
            if not isinstance(record, dict):
                fail(path, "claim judgment must be an object")
                continue
            support, grade = record.get("support"), record.get("grade")
            valid_support = isinstance(support, str) and support in SUPPORT
            decided = valid_support and support != "undetermined"
            if not valid_support or grade not in (*GRADES, None):
                fail(path, "invalid support or grade")
            elif (support == "undetermined") != (grade is None):
                fail(path, "determinate support needs a grade and undetermined support has no grade")
            if not all(nonempty(record.get(key)) for key in ("reason", "uncertainty", "failure_attribution")):
                fail(path, "reason, uncertainty and failure attribution are required")
            citations(record, path, decided)
            refs = record.get("citations")
            if decided and not any(
                isinstance(link, dict) and link.get("type") == "evidence"
                for link in (refs if isinstance(refs, list) else [])
            ):
                fail(path, "support findings require a delivered evidence reference")
    report = review.get("report")
    if not isinstance(report, dict) or set(report) != SECTIONS:
        fail("/report", "exactly one entry per report section is required")
    else:
        for section, record in report.items():
            path = "/report/" + section
            if not isinstance(record, dict) or not nonempty(record.get("text")):
                fail(path, "report section must have text")
                continue
            citations(record, path)
    links = review.get("comparison_relations")
    if not isinstance(links, list) or not links:
        fail("/comparison_relations", "at least one comparison status is required")
    else:
        for index, record in enumerate(links):
            path = f"/comparison_relations/{index}"
            if not isinstance(record, dict):
                fail(path, "comparison must be an object")
                continue
            relation = record.get("relation")
            known = isinstance(relation, str) and relation in RELATIONS
            decisive = known and relation not in {"undetermined", "no_precedent_in_retrieved_scope"}
            if not known or not nonempty(record.get("reason")):
                fail(path, "invalid comparison relation or empty reason")
            citations(record, path, decisive)
            refs = record.get("citations")
            refs = refs if isinstance(refs, list) else []
            kinds = [ref.get("type") for ref in refs if isinstance(ref, dict)]
            if decisive and ("memory" not in kinds or "claim" not in kinds):
                fail(path, "substantive comparison needs a research claim and delivered memory")
            if relation == "no_precedent_in_retrieved_scope" and not delivered_memory:
                fail(path, "no-precedent finding requires a usable comparison corpus")
    return errors
