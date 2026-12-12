"""Versioned guidance available through the formal research exchange."""
import json
from pathlib import Path
from urllib.parse import urlencode
from research_verification import VERSION as CHECK_VERSION
from scholar_modes import DEFAULT, MODES, VERSION, checked, mode_context, prompt


CONFIG = Path(__file__).resolve().parents[1] / "config/scholar/external-v1"
START = {
    "onboarding": "GET /api/s/onboarding",
    "tools": "GET /api/s/tools",
    "validate": "POST /api/s/validate",
}


def material(name):
    return json.loads((CONFIG / (name + ".json")).read_bytes())


def onboarding(store, grant=None, *, mode=DEFAULT):
    guide = material("guidance")
    context = store.mode_for_grant(grant) if grant is not None else mode_context(checked(mode), VERSION, "preview")
    supplement = prompt(context["mode_guidance_version"])["modes"][context["research_mode"]]
    guide = {**guide, **context, "mode_guidance": supplement, "verification": material("verification-guide")}
    if grant is None:
        return {**guide, "scope": "共用引導預覽。授權後會加入該次題目、版本與入口。", "routes": START}
    solutions = []
    for ref in json.loads(grant["refs"]):
        identity = ref["solution_id"]
        revision = ref["solution_revision"]
        scheme = store.solutions.get(identity, str(revision))
        query = urlencode({"id": identity, "revision": revision})
        solutions.append({
            **ref, "title": scheme["title"], "url": "/api/s/solution?" + query,
            "authorized_brief": material("home-credit-brief") if identity == "home-aloan" else None,
        })
    return {**guide, "direction": grant["title"], "solutions": solutions,
            "verification_resources": store.verification_resources(grant, json.loads(grant["refs"])),
            "routes": {**START, "knowledge": "GET /api/s/knowledge", "contract": "GET /api/s/contract",
                       "inheritance": "GET /api/s/inheritance"}}


def extend_contract(contract):
    contract["authoring"] = {
        "overview": "寫知識貢獻及主要發現。三層九維度由 E 產生，不填分數。",
        "references": "列出實際來源的 ID、名稱與版本或定位。",
        "evidence": "列出支持主張的資料、產物與條件。可附有證據的數值表。",
        "claims": "可加 evidence 指向證據 ID。原有 artifacts 仍可引用，擴充版可留空。",
        "artifacts": "使用必要附件。使用擴充欄位時可留空清單。",
        "optional_fields": ["supersedes", "claims[].baseline", "claims[].evaluation", "sharing", "verification"],
        "validate": START["validate"],
        "schema": "GET /api/s/authoring?item=schema",
        "example": "GET /api/s/authoring?item=example",
    }
    contract["authoring"]["research_mode"] = {
        "values": list(MODES),
        "source": "科研授權。平台自動保存，作者可以省略；若提供，須與本次授權一致。",
    }
    contract["authoring"]["verification"] = {**material("verification-guide"), "version": CHECK_VERSION}
    return contract
