"""Validation for the R3 exchange, R1 observations and ResearchHandoff v1."""
from decimal import Decimal, DecimalException, ROUND_HALF_UP
import json
import math

from jsonschema import Draft202012Validator
from r2_query import compile_query
from r2_session import validate

EXCHANGE_VERSION = "r3-exchange.v1"
R1_VERSION = "r1-output.v1"
HANDOFF_VERSION = "research-handoff.v1"


def load_object(raw):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate_key: {key}")
            obj[key] = value
        return obj

    def nonfinite(token):
        raise ValueError(f"nonfinite: {token}")

    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            nonfinite(token)
        return value

    value = json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite, parse_float=finite_float)
    if not isinstance(value, dict):
        raise ValueError("expected_object")
    return value


def check_schema(schema, value):
    error = next(Draft202012Validator(schema).iter_errors(value), None)
    if error:
        path = ".".join(map(str, error.absolute_path)) or "$"
        raise ValueError(f"{path}: {error.validator}")


def need(ok, error):
    if not ok:
        raise ValueError(error)


def parse_action(raw, schema, tools, catalog, remaining, per_turn):
    need(len(raw.encode()) <= 65536, "response_byte_limit")
    text = raw.strip()
    if text.startswith("```json\n") and text.endswith("\n```"):
        text = text[8:-4]
    try:
        action = load_object(text)
    except ValueError as exc:
        raise ValueError(f"invalid_json: {exc}") from exc
    check_schema(schema, action)
    need(action["decision"].strip(), "decision_required")
    if action["type"] == "final":
        need(action["output"] is not None and not action["calls"], "final_requires_output_and_empty_calls")
        out = action["output"]
        loc, content = out["positioning"], out["content"]
        need(all(loc[k].strip() for k in ("subject", "question", "motivation")), "incomplete_positioning")
        need(loc["primary_area"] is not None or (loc["classification_note"] or "").strip(),
             "classification_note_required")
        need(all(s.strip() for s in (content["direction"]["text"],content["summary"],
                                    content["value"],content["stop_reason"])), "incomplete_research_content")
        if content["deliverable_type"] in {"proposal","research_gap"}:
            need((content["next_approach"] or "").strip(), "next_approach_required")
        return action, []
    need(action["output"] is None and 1 <= len(action["calls"]) <= min(remaining,per_turn),
         "tool_batch_out_of_bounds")

    # Validate and compile every request before any real dispatch.
    batch = []
    for index, request in enumerate(action["calls"]):
        tool = request["tool"]
        try:
            need(tool in tools, "tool_disabled")
            need(len(request["args_json"].encode()) <= 8192, "arguments_byte_limit")
            args = load_object(request["args_json"])
            check_schema(tools[tool]["args_schema"], args)
            if tool == "query":
                compile_query(args, catalog)
            elif tool in {"table","field"}:
                need(args["table"] in catalog["tables"], "unavailable_table")
                if tool == "field":
                    need(args["column"] in catalog["tables"][args["table"]]["fields"], "unavailable_column")
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
            raise ValueError(f"calls.{index}: {type(exc).__name__}: {exc}") from exc
        batch.append((tool,args))
    return action,batch


def evaluate(output, events):
    responses = {e["seq"]: e["response"] for e in events if e["kind"] == "response"}
    checks, source_events = [], set()
    for index, claim in enumerate(output["lifecycle"]["evidence"]):
        issues = []
        values = []
        refs = claim["refs"]
        if not refs and (claim["kind"] == "observation" or claim["support"] in {"supported","not_supported"}):
            issues.append("missing_evidence")
        for ref in refs:
            citation = {k: ref[k] for k in ("event", "source")}
            errors = validate(events, [citation])
            if errors:
                issues.extend(errors)
                continue
            result = responses[ref["event"]]
            if "data" not in result:
                issues.append("source_has_no_data")
                continue
            source_events.add(ref["event"])
            row, column = ref["row"], ref["column"]
            if row is None and column is None:
                continue
            try:
                if type(row) is not int or row < 0 or not isinstance(column,str):
                    raise ValueError("cell_coordinates")
                value = result["data"]["rows"][row][result["data"]["columns"].index(column)]
                values.append(value)
            except (KeyError, IndexError, TypeError, ValueError):
                issues.append("invalid_result_cell")

        numeric = claim["numeric"]
        expected = None
        if numeric:
            method, digits = numeric["method"], numeric["digits"]
            if method == "other" or len(values) != len(refs):
                issues.append("numeric_unverifiable")
            elif not 0 <= digits <= 12:
                issues.append("invalid_numeric_precision")
            else:
                try:
                    if any(type(v) not in (int,float) for v in values):
                        raise ValueError("not_numeric")
                    operands = [Decimal(str(v)) for v in values]
                    claimed = Decimal(str(numeric["value"]))
                    if method == "direct":
                        actual, = operands
                    elif method == "percentage_point_difference":
                        a,b,c,d = operands
                        actual = 100*(a/b-c/d)
                    else:
                        a,b = operands
                        actual = a-b if method == "difference" else a/b
                        if method == "percent":
                            actual *= 100
                    expected = actual if method == "direct" else actual.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
                    if claimed != expected:
                        issues.append("numeric_mismatch")
                except (DecimalException, ValueError, OverflowError):
                    issues.append("numeric_unverifiable")
        checks.append({"evidence_index":index,"refs":len(refs),"issues":issues,
                       "expected":str(expected) if expected is not None else None})
    for index, _ in enumerate(output["lifecycle"]["relations"]):
        checks.append({"relation_index":index,"issues":["research_target_not_in_context"]})
    all_issues = {issue for check in checks for issue in check["issues"]}
    if all_issues - {"numeric_unverifiable"}:
        status = "issues"
    elif all_issues or not source_events:
        status = "insufficient"
    else:
        status = "pass"
    return {"verification":status,"checks":checks,"source_events":sorted(source_events)}
