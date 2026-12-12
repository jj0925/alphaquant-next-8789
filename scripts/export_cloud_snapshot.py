"""Export the authorized formal publications as a separate cloud reading snapshot."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from cloud_edge import LIMIT, envelope, json_bytes
from evaluation_supplements import load as supplemental_checks
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from scholar_modes import submission_context


def select(obj, keys):
    return {key:obj[key] for key in keys if key in obj}


def export(directory, official):
    catalog = SolutionCatalog()
    demos = Demonstrations(catalog, official_receipt=official)
    solutions, demonstrations = {}, {}
    for item in catalog.index["solutions"]:
        identity = item["ref"]["solution_id"]
        ref = identity, str(item["ref"]["revision"])
        key = "@".join(ref)
        solutions[key] = catalog.get(*ref)
        demonstrations[key] = demos.for_solution(identity, item["ref"]["revision"])
    db_path = (directory / "exchange.sqlite3").resolve(strict=True)
    research = {}
    with closing(sqlite3.connect(db_path.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory = sqlite3.Row
        for ident, manifest, at, body, evaluation, decision in db.execute("""SELECT id,digest,at,body,evaluation,decision
                               FROM submissions WHERE state='admitted' AND decision IS NOT NULL ORDER BY at DESC"""):
            admission = json.loads(decision)
            if admission.get("cloud_snapshot") is not True:
                continue
            paper = json.loads(body)
            safe = select(paper, ("format","title","area","tags","solutions","changes","claims","arm"))
            safe["artifacts"] = [select(item,("id","name","kind","purpose","bytes")) for item in paper["artifacts"]]
            evaluation = select(json.loads(evaluation),("summary","recommendation","layers","rubric",
                                                        "checks","evaluation_version","finished")) if evaluation else None
            base = {"id":ident,"sha256":manifest,"state":"admitted","submitted_at":at}
            base.update(submission_context(db, ident) or {})
            research[ident] = {"card":{**base,"title":paper["title"]},
                               "publication":{**base,"srp":safe,"evaluation":evaluation,
                                              "supplemental_checks":supplemental_checks(directory, ident, manifest, paper),
                                              "decision":select(admission,("decision","knowledge","at")),
                                              "artifact_downloads":[]}}
    value = envelope({"catalog":catalog.index,"solutions":solutions,"demos":demonstrations,"research":research})
    data = json_bytes(value)
    if len(data) > LIMIT:
        raise ValueError("Authorized publication snapshot exceeds the current size limit.")
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path,required=True)
    cli.add_argument("--official-receipt",type=Path)
    args = cli.parse_args()
    sys.stdout.buffer.write(export(args.data,args.official_receipt))


if __name__=="__main__":
    main()
