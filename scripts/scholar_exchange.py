"""Project executed tool exchanges from a single Scholar Session."""
from r2_query import wire
from scholar_phase01 import require


def paired_tool_response(events, response_event, response):
    journal = {event["seq"]: event for event in events}
    observed = journal.get(response_event, {})
    require(wire(observed.get("response")) == wire(response), "journal_response_mismatch")
    record = {"response_event": response_event, "response": response}
    if observed["kind"] == "scholar_tool_denied":
        # There is an observed rejection but no dispatched R2 request.
        return record
    require(observed["kind"] == "response", "unexpected_tool_event")
    request_event = observed["request"]
    request = journal.get(request_event, {})
    require(request.get("kind") == "call" and request["tool"] == response["tool"]
            and request_event < response_event, "journal_request_mismatch")
    return {**record, "request_event": request_event,
            "request": {"tool": request["tool"], "args": request["args"]}}
