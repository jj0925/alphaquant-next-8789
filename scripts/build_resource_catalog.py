"""Operator-only materialization of metadata for the frozen exploration snapshot."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

from build_home_credit import reader

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/r2-resources/catalog.json"
SNAP = ROOT / "data/r21-v1"
GRAINS = {
    "application_train": "每筆申請貸款",
    "bureau": "每筆向聯徵機構通報的歷史信用",
    "bureau_balance": "每筆聯徵信用每個有紀錄的月份",
    "previous_application": "每筆歷史申請",
    "POS_CASH_balance": "歷史 POS／現金貸款的月度狀態",
    "credit_card_balance": "歷史信用卡帳戶的月度狀態",
    "installments_payments": "分期付款或缺繳紀錄",
}


def build(dictionary, output=OUTPUT):
    manifest = json.loads((SNAP / "operator/manifest.json").read_text())
    raw = dictionary.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != manifest["sources"]["HomeCredit_columns_description"]["sha256"]:
        raise ValueError("Dictionary differs from frozen manifest")
    lookup = {}
    for row in csv.DictReader(io.StringIO(raw.decode("cp1252"), newline="")):
        table = row["Table"].removesuffix(".csv").replace("application_{train|test}", "application_train")
        lookup.setdefault((table, row["Row"].strip()), []).append({
            "entry": row[""], "source_column": row["Row"], "description": row["Description"], "special": row["Special"]})
    tables = {}
    with reader(SNAP / "explore/home_credit.duckdb") as db:
        if {r[0] for r in db.execute("SHOW TABLES").fetchall()} != GRAINS.keys():
            raise ValueError("Unexpected snapshot tables")
        for t, grain in GRAINS.items():
            schema = db.execute(f'DESCRIBE "{t}"').fetchall()
            if [r[0] for r in schema] != manifest["sources"][t]["columns"]:
                raise ValueError(f"Schema mismatch: {t}")
            fields = {}
            for name, dtype, *_ in schema:
                entries = lookup.pop((t, name), [])
                state = "missing" if not entries else "ambiguous" if len(entries) > 1 else "documented"
                fields[name] = dict(type=dtype, status=state, entries=entries)
            parent = None
            if t in ("bureau", "previous_application"):
                parent = ["application_train", ["SK_ID_CURR"]]
            elif t == "bureau_balance":
                parent = ["bureau", ["SK_ID_BUREAU"]]
            elif t != "application_train":
                parent = ["previous_application", ["SK_ID_PREV", "SK_ID_CURR"]]
            tables[t] = dict(grain=grain, parent=parent, rows=manifest["rows"][t]["explore"], fields=fields)
    other = {"application_test": "隔離：官方測試申請", "sample_submission": "僅格式參考",
             "HomeCredit_columns_description": "欄位說明來源"}
    if set(manifest["sources"]) != tables.keys() | other.keys():
        raise ValueError("Incomplete resource map")
    catalog = dict(snapshot="r21-v1", split_sha256=manifest["split_sha256"], dictionary_sha256=sha,
                   tables=tables, other=other, unmatched=[dict(table=t, column=c, entries=v) for (t,c),v in lookup.items()])
    output.parent.mkdir(exist_ok=True)
    tmp = output.with_suffix(".tmp")
    tmp.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    tmp.replace(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dictionary", type=Path)
    build(p.parse_args().dictionary)
