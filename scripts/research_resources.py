"""Read the research brief and published metadata. All output is UTF-8 JSON."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data/r2-resources/catalog.json"
BRIEF = ROOT / "docs/R22_RESEARCH_BRIEF.md"
TOOLS = ["brief", "map", "table TABLE", "field TABLE COLUMN", "gaps"]
OFFICIAL = "https://www.kaggle.com/competitions/home-credit-default-risk"


def respond(catalog, tool, table=None, column=None, *, brief=BRIEF):
    tables = catalog["tables"]
    refs = ["r21-v1/split/sha256:" + catalog["split_sha256"]]
    result = dict(version=1, snapshot=catalog["snapshot"], tool=tool, source_refs=refs)
    if table is not None and table not in tables:
        return dict(result, error={"code": "unknown_or_unavailable_table", "hint": "map"})
    if tool == "brief":
        text = brief.read_text(encoding="utf-8-sig")
        refs.extend([OFFICIAL + "/overview/description", OFFICIAL + "/data", "docs/R21_DATA_SCOPE.md",
                     "brief/sha256:" + hashlib.sha256(text.encode()).hexdigest(),
                     "dictionary/sha256:" + catalog["dictionary_sha256"]])
        payload = {"markdown": text}
    elif tool == "map":
        refs.extend([OFFICIAL + "/data", "docs/R21_DATA_SCOPE.md"])
        payload = {"tools": TOOLS, "explore": {t: {k:v for k,v in item.items() if k != "fields"}
                   for t,item in tables.items()}, "other_resources": catalog["other"]}
    elif tool == "table":
        refs.extend([OFFICIAL + "/data", "r21-v1/schema/" + table])
        item = tables[table]
        payload = {**item, "fields": list(item["fields"])}
    elif tool == "field":
        refs.extend(["dictionary/sha256:" + catalog["dictionary_sha256"], "r21-v1/schema/" + table])
        if column not in tables[table]["fields"]:
            return dict(result, error={"code": "unknown_column", "hint": "table " + table})
        payload = dict(table=table, column=column, **tables[table]["fields"][column])
    elif tool == "gaps":
        refs.append("dictionary/sha256:" + catalog["dictionary_sha256"])
        payload = {"fields_to_review": [[t,c,f["status"]] for t,item in tables.items()
                   for c,f in item["fields"].items() if f["status"] != "documented"],
                   "unmatched_entries": catalog["unmatched"]}
    else:
        raise ValueError(tool)
    return dict(result, data=payload)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="tool", required=True)
    for name in ("brief", "map", "table", "field", "gaps"):
        cmd = sub.add_parser(name)
        if name in ("table", "field"):
            cmd.add_argument("table")
        if name == "field":
            cmd.add_argument("column")
    args = p.parse_args()
    if not CATALOG.is_file():
        p.exit(2, "Missing published metadata. Run build_resource_catalog.py first.\n")
    result = respond(json.loads(CATALOG.read_text(encoding="utf-8")), **vars(args))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int("error" in result)


if __name__ == "__main__":
    sys.exit(main())
