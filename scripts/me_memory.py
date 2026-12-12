"""Versioned Memory snapshots and role-filtered local retrieval."""

import argparse
import hashlib
import json
import re
from pathlib import Path


KINDS = {"hypothesis", "method", "result", "warning"}
AUDIENCES = {"evolution", "scholar"}
FACETS = {"research_area", "entity", "table", "grain", "method", "feature", "model",
          "time_window", "split", "direction", "risk"}
STATUSES = {
    "selected": {"selected", "pending", "excluded"},
    "rights": {"pending", "cleared", "denied"},
    "review": {"pending", "approved", "quarantined", "revoked"},
    "verification": {"unverified", "supported", "contradicted", "undetermined"},
}


def digest(body):
    return hashlib.sha256(body).hexdigest()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def sha_file(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else stream_digest(file)


def stream_digest(file):
    h = hashlib.sha256()
    for chunk in iter(lambda: file.read(65536), b""):
        h.update(chunk)
    return h.hexdigest()


def locate(root, relative):
    """Only regular files under the configured local source root are locatable."""
    token = Path(relative)
    if token.is_absolute() or token.drive or ".." in token.parts:
        raise ValueError("Invalid evidence file path")
    target = (root / token).resolve(strict=True)
    if not target.is_relative_to(root.resolve()) or not target.is_file():
        raise ValueError("Evidence is outside the configured source root")
    return target


def resolve_evidence(root, reference, *, check_digest=True):
    path = locate(root, reference["file"])
    if check_digest and sha_file(path) != reference["sha256"]:
        raise ValueError("Evidence file differs from the pinned version")
    kind = reference["kind"]
    if kind == "json_pointer":
        pointer = reference["pointer"]
        if path.suffix != ".json" or not isinstance(pointer, str) or not pointer.startswith("/"):
            raise ValueError("Structured evidence requires a JSON file and absolute JSON pointer")
        value = json.loads(path.read_bytes())
        for token in pointer[1:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            if isinstance(value, dict):
                if token not in value:
                    raise ValueError("Structured evidence field is missing")
                value = value[token]
            elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", token) and int(token) < len(value):
                value = value[int(token)]
            else:
                raise ValueError("Structured evidence position is invalid")
        return json_bytes(value).decode("utf-8")
    start, end = reference["start"], reference.get("end", reference["start"])
    if type(start) is not int or type(end) is not int or not 1 <= start <= end:
        raise ValueError("Evidence locations must be positive ordered indexes")
    if kind == "cell":
        if path.suffix != ".ipynb":
            raise ValueError("Cell references require a notebook")
        cells = json.loads(path.read_bytes())["cells"]
        values = ["".join(cell["source"]) for cell in cells]
    elif kind == "line":
        if path.suffix not in {".md", ".py", ".txt", ".csv", ".log"}:
            raise ValueError("Line references require a recognized text file")
        values = path.read_text(encoding="utf-8-sig").splitlines()
    else:
        raise ValueError("Unsupported evidence locator")
    if end > len(values):
        raise ValueError("Evidence location is outside the pinned file")
    return "\n".join(values[start - 1:end])


def _indexed(records, category):
    indexed = {}
    for record in records:
        identity = record["id"]
        if not isinstance(identity, str) or not identity or identity in indexed:
            raise ValueError(f"Missing or repeated {category} ID")
        indexed[identity] = record
    return indexed


def _governance(record):
    for key, values in STATUSES.items():
        if record.get(key) not in values:
            raise ValueError(f"Invalid or missing governance field: {key}")
    audiences = record.get("audiences", [])
    if not isinstance(audiences, list) or not set(audiences) <= AUDIENCES:
        raise ValueError("Invalid permitted audiences")
    if audiences and (record["rights"] != "cleared" or record["review"] != "approved"
                      or record["selected"] != "selected" or not record.get("authorization_ref")):
        raise ValueError("Publication needs explicit authorization and approved rights and review")


def compile_snapshot(seed, root, *, collections=None):
    sources = _indexed(seed["sources"], "source")
    units = _indexed(seed["units"], "unit")
    roots = {"default": root, **(collections or {})}
    for source in sources.values():
        _governance(source)
        collection = source.get("collection", "default")
        current = sha_file(locate(roots[collection], source["file"]))
        if "sha256" in source and current != source["sha256"]:
            raise ValueError("Source bytes changed after review")
        source["sha256"] = current
    cached_hashes = {(item.get("collection", "default"), item["file"]): item["sha256"]
                     for item in sources.values()}
    for unit in units.values():
        _governance(unit)
        if unit["source"] not in sources or unit["kind"] not in KINDS or not unit["evidence"]:
            raise ValueError("Every unit needs a source, recognized kind and evidence")
        _validate_facets(unit.get("facets", {}))
        collection = sources[unit["source"]].get("collection", "default")
        for ref in unit["evidence"]:
            key = (collection, ref["file"])
            if key not in cached_hashes:
                cached_hashes[key] = sha_file(locate(roots[collection], ref["file"]))
            if "sha256" in ref and ref["sha256"] != cached_hashes[key]:
                raise ValueError("Evidence bytes changed after review")
            ref["sha256"] = cached_hashes[key]
            resolve_evidence(roots[collection], ref)
        for relation in unit.get("relations", []):
            if relation["unit"] not in units or not relation["kind"] or relation["unit"] == unit["id"]:
                raise ValueError("Invalid knowledge relation")
    body = {"version": 1, "sources": list(sources.values()), "units": list(units.values())}
    for field in ("parent_snapshot", "rights_attestation_sha256"):
        if field in seed:
            if not isinstance(seed[field], str) or not re.fullmatch(r"[a-f0-9]{64}", seed[field]):
                raise ValueError("Invalid lineage fingerprint")
            body[field] = seed[field]
    if "synonyms" in seed:
        synonyms = seed["synonyms"]
        if not isinstance(synonyms, dict) or any(
            not isinstance(key, str) or not normalize(key) or not isinstance(values, list) or not values
            or any(not isinstance(value, str) or not normalize(value) for value in values)
            for key, values in synonyms.items()
        ):
            raise ValueError("Synonyms must map queryable terms to nonempty alias lists")
        body["synonyms"] = synonyms
    return {"snapshot_id": digest(json_bytes(body)), **body}


def load_snapshot(path):
    bundle = json.loads(path.read_bytes())
    content = {key: val for key, val in bundle.items() if key != "snapshot_id"}
    if bundle.get("snapshot_id") != digest(json_bytes(content)):
        raise ValueError("Snapshot hash mismatch")
    return bundle


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.casefold()))


def matches(term, query):
    normalized = normalize(term)
    if not normalized:
        return False
    if normalized.isascii():
        return f" {normalized} " in f" {query} "
    return normalized in query


def _validate_facets(facets):
    if not isinstance(facets, dict) or not set(facets) <= FACETS:
        raise ValueError("Unknown knowledge facet")
    for values in facets.values():
        if not isinstance(values, list) or not values or any(
            not isinstance(value, str) or not value.strip() or len(value) > 100 for value in values
        ):
            raise ValueError("Knowledge facet values must be nonempty labels")


def _visible(record, audience):
    return (audience in record.get("audiences", []) and record.get("selected") == "selected"
            and record.get("rights") == "cleared" and record.get("review") == "approved"
            and bool(record.get("authorization_ref")))


def retrieve(bundle, query, *, audience, limit=6, admission=None, facets=None, source_filter=None):
    if audience not in AUDIENCES | {"local_review"} or not 1 <= limit <= 20:
        raise ValueError("Invalid retrieval audience or limit")
    facets = {} if facets is None else facets
    _validate_facets(facets)
    if not isinstance(query, str) or (not query.strip() and not facets) or len(query) > 500:
        raise ValueError("Provide a query up to 500 characters or an explicit facet filter")
    sources = {s["id"]: s for s in bundle["sources"]}
    if source_filter:
        sources = {identity: source for identity, source in sources.items() if source_filter(source)}
    eligible = {}
    permissions = {}
    for unit in bundle["units"]:
        identity = unit["id"]
        if unit["source"] not in sources:
            continue
        if audience == "local_review":
            eligible[identity] = unit
        elif admission and _visible(unit, audience) and _visible(sources[unit["source"]], audience):
            permit = admission(identity)
            if permit:
                eligible[identity] = unit
                permissions[identity] = permit
    requested = normalize(query)
    topics = {normalize(key): alias for key, names in bundle.get("synonyms", {}).items()
              if (alias := next((name for name in [key, *names] if matches(name, requested)), None))}
    hits = []
    for unit in eligible.values():
        labels = unit.get("facets", {})
        if not all(
            {normalize(value) for value in values} & {normalize(value) for value in labels.get(key, [])}
            for key, values in facets.items()
        ):
            continue
        raw = sorted({label for label in unit["tags"] if matches(label, requested)})
        via = {label: topics[normalize(label)] for label in unit["tags"]
               if normalize(label) in topics and label not in raw}
        if raw or via or (facets and not requested):
            score = sum(len(normalize(label)) for label in raw) + sum(len(normalize(found)) for found in via.values())
            hits.append((score, unit["id"], raw + [f"{found} → {label}" for label, found in via.items()]))
    results = []
    for score, unit_id, reasons in sorted(hits, key=lambda hit: (-hit[0], hit[1]))[:limit]:
        unit = eligible[unit_id]
        source = sources[unit["source"]]
        result = {key: unit[key] for key in (
            "id", "source", "kind", "summary", "conditions", "limitations", "tags", "verification"
        )}
        result.update({"reasons": reasons, "score": score,
                  "relations": [{"unit": r["unit"], "kind": r["kind"]}
                                for r in unit.get("relations", []) if r["unit"] in eligible],
                  "source_title": source["title"], "source_url": source["url"],
                  "source_sha256": source["sha256"], "facets": unit.get("facets", {})})
        if audience == "local_review":
            result["evidence"] = unit["evidence"]
        else:
            result["use"] = permissions[unit_id]
            result["evidence"] = [
                {key: ref[key] for key in ("sha256", "kind", "start", "end", "pointer") if key in ref}
                for ref in unit["evidence"]
            ]
        results.append(result)
    return {"snapshot_id": bundle["snapshot_id"], "query": query, "audience": audience,
            "limit": limit, "facets": facets, "total_hits": len(hits), "hits": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("freeze")
    create.add_argument("--seed", type=Path, required=True)
    create.add_argument("--source-root", type=Path, required=True)
    create.add_argument("--scholar-root", type=Path)
    create.add_argument("--directory", type=Path, required=True)
    query = commands.add_parser("search")
    query.add_argument("--snapshot", type=Path, required=True)
    query.add_argument("--audience", choices=sorted(AUDIENCES), required=True)
    query.add_argument("--ledger", type=Path)
    query.add_argument("--consumer")
    query.add_argument("--revision")
    query.add_argument("query")
    args = parser.parse_args()
    if args.command == "freeze":
        collections = {"scholar": args.scholar_root} if args.scholar_root else None
        bundle = compile_snapshot(json.loads(args.seed.read_bytes()), args.source_root, collections=collections)
        args.directory.mkdir(parents=True, exist_ok=True)
        path = args.directory / (bundle["snapshot_id"] + ".json")
        payload = json_bytes(bundle)
        try:
            with path.open("xb") as output:
                output.write(payload)
        except FileExistsError:
            if path.read_bytes() != payload:
                raise ValueError("Existing snapshot bytes mismatch")
        print(path)
    else:
        bundle = load_snapshot(args.snapshot)
        if args.ledger:
            from me_governance import Governance
            result = Governance(args.ledger).search(
                bundle, args.query, audience=args.audience, consumer=args.consumer,
                case_version=args.revision,
            )
        else:
            result = retrieve(bundle, args.query, audience=args.audience)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
