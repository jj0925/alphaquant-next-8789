"""Compare verified Scholar evidence across cases without conflating it with novelty."""

from collections import defaultdict
from itertools import combinations

from me_baseline import read_json
from me_evidence import digest


def cross_case_evidence(archive, baseline):
    common_data = defaultdict(dict)
    studies = {}
    for case in baseline["cases"]:
        if case["layer1"]["status"] == "fail":
            continue
        name = case["case"]
        package = read_json(archive / name / "revision-v0.2.3.json")
        if package["payload_sha256"] != case["seal"] or case["seal"] != digest(
            {key: value for key, value in package.items() if key != "payload_sha256"}
        ):
            raise ValueError("Cross-case evidence requires verified revision input")
        studies[name] = {
            "case": name, "type": case["research_type"], "seal": case["seal"],
            "submitted_at": case["source"]["submitted_at"], "visibility": case["source"]["visibility"],
        }
        for identifier, reference in package["evidence"]["references"].items():
            if reference["tool"] != "query" or reference["data"]["truncated"]:
                continue
            spec = reference["request"]
            same_operation = {key: value for key, value in spec.items() if key not in {"limit", "parent"}}
            same_operation["parent"] = bool(spec.get("parent"))
            groups = reference["data"]["columns"]
            data_sha = digest(reference["data"])
            normalized = digest({"query": same_operation, "columns": groups,
                                 "scope": package["platform"]["snapshot"]["split_sha256"]})
            common_data[(normalized, data_sha)][name] = identifier
    pairs = defaultdict(list)
    for (_, data_sha), group in common_data.items():
        for left, right in combinations(sorted(group), 2):
            pairs[(left, right)].append({"type": "same_scope_aggregate", "left_ref": group[left],
                                        "right_ref": group[right], "result_sha256": data_sha})
    for overlap in baseline["evidence_byte_overlap"]:
        left, right = overlap["left"], overlap["right"]
        k = left["case"], right["case"]
        pairs[k].append({"type": "identical_attachment", "left_ref": left["artifact"],
                         "right_ref": right["artifact"], "result_sha256": overlap["sha256"]})
    return {
        "studies": list(studies.values()),
        "pairs": [{"left": left, "right": right, "shared_evidence": evidence,
                   "research_question_overlap": "undetermined", "knowledge_increment": "undetermined"}
                  for (left, right), evidence in sorted(pairs.items())],
        "visibility": "later retrospective review; earlier author knowledge is undetermined",
    }
