"""Validate the structured supplement without changing the external SRP version."""
from math import isfinite
from urllib.parse import urlsplit

from jsonschema import Draft7Validator

from scholar_external import list_of
from scholar_guidance import material


DETAIL_FIELDS = ("overview", "references", "evidence")


class PaperIssue(ValueError):
    def __init__(self, field, message, correction):
        super().__init__(message)
        self.detail = {"field": field, "message": message, "correction": correction}


def safe_url(value):
    if any(char.isspace() or char == "\\" or ord(char) < 32 for char in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme in ("http", "https") and bool(url.hostname) and not (url.username or url.password)
    except ValueError:
        return False


def validate_details(paper):
    values = {key: paper[key] for key in DETAIL_FIELDS if key in paper}
    if not values:
        return False
    error = next(Draft7Validator(material("evidence.schema")).iter_errors(values), None)
    if error:
        path = ".".join(str(part) for part in error.absolute_path)
        # Do not echo raw draft values, which can include private text or a credential.
        if error.validator == "required":
            missing = next(key for key in error.validator_value if key not in error.instance)
            path = ".".join(filter(None, (path, missing)))
            message = "缺少必要欄位。"
        else:
            message = "欄位型態、長度或清單不符證據契約。"
        raise PaperIssue("srp" + ("." + path if path else ""), message,
                         "讀取契約的 authoring.schema 與 example，再修正該欄位。")

    ref_ids = set()
    for i, ref in enumerate(values["references"]):
        if ref["id"] in ref_ids:
            raise PaperIssue(f"srp.references.{i}.id", "來源 ID 重複。", "使用唯一 ID 並同步修改引用。")
        ref_ids.add(ref["id"])
        if "url" in ref and not safe_url(ref["url"]):
            raise PaperIssue(f"srp.references.{i}.url", "來源網址需為無憑證的 HTTP(S) 網址。",
                             "可以省略網址，改在 source 提供版本及位置。")
    evidence_ids = set()
    artifact_ids = {a.get("id") for a in paper.get("artifacts", []) if isinstance(a, dict)}
    for i, row in enumerate(values["evidence"]):
        prefix = f"srp.evidence.{i}"
        if row["id"] in evidence_ids:
            raise PaperIssue(prefix + ".id", "證據 ID 重複。", "使用唯一證據 ID。")
        evidence_ids.add(row["id"])
        if set(row["references"]) - ref_ids:
            raise PaperIssue(prefix + ".references", "引用了未知來源。", "使用 references 清單中的來源 ID。")
        if set(row["artifacts"]) - artifact_ids:
            raise PaperIssue(prefix + ".artifacts", "引用了未列入稿件的附件。", "使用附件清單的 ID。")
        if not (row["references"] or row["artifacts"]):
            raise PaperIssue(prefix, "證據缺少可追溯來源。", "連上實際使用的來源或附件。")
        measurements = row.get("measurements", {}).get("values", [])
        if any(abs(item["value"]) > 1.7976931348623157e308 or not isfinite(item["value"]) for item in measurements):
            raise PaperIssue(prefix + ".measurements", "量測值必須是有限數字。", "修正值或省略量測表。")
    for i, claim in enumerate(paper["claims"]):
        refs = list_of(claim.get("evidence", []), 24, empty=True)
        if not all(isinstance(value, str) and value in evidence_ids for value in refs):
            raise PaperIssue(f"srp.claims.{i}.evidence", "引用了未知證據 ID。", "使用 evidence 清單中存在的 ID。")
        if not (refs or claim["artifacts"]):
            raise PaperIssue(f"srp.claims.{i}", "此主張缺少證據。", "連到實際證據或附件，或將推測留在討論。")
    return True


def issue_detail(error):
    if isinstance(error, PaperIssue):
        return error.detail
    message = str(error)
    for word, field, correction in (
        ("附件", "srp.artifacts", "核對附件 ID、檔名、類型、SHA-256 與 bytes，依預檢補檔。"),
        ("ARM", "srp.arm", "保留契約列出的八個非空核心章節。"),
        ("拼圖", "srp.changes", "核對授權方案及實際使用的拼圖版本。"),
        ("主張", "srp.claims", "核對每一主張的 ID、來源、範圍及相關證據。"),
        ("方案", "srp.solutions", "使用已授權方案的 ID 和版本。"),
        ("提交鍵", "idempotency_key", "同稿沿用同一鍵，改稿使用新鍵。"),
    ):
        if word in message:
            return {"field": field, "message": message, "correction": correction}
    return {"field": "srp", "message": message, "correction": "對照 GET /api/s/contract，再以預驗入口檢查。"}
