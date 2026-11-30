"""Evidence rules: a failed reference never confirms a protective effect."""


def paired_verdict(reference_allowed, controlled_allowed):
    """Return a three-state verdict for a permissive/restrictive pair."""
    if reference_allowed is not True or controlled_allowed is None:
        return "inconclusive"
    return "confirmed" if controlled_allowed is False else "not_confirmed"


def network_error_kind(result):
    if result.get("reachable"):
        return "http_response"
    message = result.get("error", "").lower()
    if "timed out" in message or "timeout" in message:
        return "timeout"
    if "connection refused" in message:
        return "connection_refused"
    if "unreachable" in message or "no route" in message:
        return "network_unreachable"
    return "other_error"
