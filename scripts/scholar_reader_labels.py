"""Read-only labels for the human reader's already authorized research references."""
import json
import re
from urllib.parse import parse_qs, urlsplit

from scholar_modes import submission_context


def display_context(store, db, account, paper):
    context = {"solutions": {}, "pieces": {}, "references": {}, "related_knowledge": {}}
    for ref in paper["solutions"]:
        identity, revision = ref["solution_id"], ref["solution_revision"]
        solution = store.solutions.get(identity, str(revision))
        if not solution:
            continue
        key = f"{identity}@{revision}"
        context["solutions"][key] = solution["title"]
        for item in solution["pieces"]:
            context["pieces"][f"{key}:{item['id']}"] = {
                "title": item["title"], "solution": solution["title"],
            }
    for item in paper.get("references", []):
        source = item["source"]
        match = (re.search(r"\b([a-f0-9]{32})\b", source) if "AlphaQuant" in source else None)
        ident = match.group(1) if match else None
        if ident is None and item.get("url"):
            url = urlsplit(item["url"])
            if url.hostname in {"127.0.0.1", "localhost", "alphaquant-next-hybrid-v1.southeastasia.cloudapp.azure.com"}:
                query = parse_qs(url.query)
                if query.get("view") == ["paper"] and re.fullmatch("[a-f0-9]{32}", query.get("id", [""])[0]):
                    ident = query["id"][0]
        if not ident:
            for ref in paper["solutions"]:
                identity, revision = ref["solution_id"], ref["solution_revision"]
                key = f"{identity}@{revision}"
                matching = re.search(rf"\b{re.escape(identity)}(?:@| revision ){revision}\b", source)
                if matching and key in context["solutions"]:
                    context["related_knowledge"][item["id"]] = {
                        "solution_id": identity, "revision": revision, "title": context["solutions"][key],
                    }
                    break
            continue
        row = db.execute("""SELECT s.body,s.state,g.owner FROM submissions s JOIN grants g ON g.id=s.task
                            WHERE s.id=?""", (ident,)).fetchone()
        if not row or (row["state"] != "admitted" and row["owner"] != account.username and account.role != "admin"):
            continue
        cited = json.loads(row["body"])
        selected = set(re.findall(r"\bC[0-9]+\b", source))
        context["references"][item["id"]] = {
            "id": ident, "title": cited["title"], "state": row["state"],
            "claims": [{"id": c["id"], "title": c.get("title") or c["statement"]} for c in cited["claims"] if c["id"] in selected],
            **submission_context(db, ident),
        }
    return context
