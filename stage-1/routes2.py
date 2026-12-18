import json
import os

def handle_tokens(state, body, role):
    if role != "ops":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    new_token = body.get("token")
    day = body.get("day", 0)
    role_type = body.get("role")
    team_id = body.get("team_id")
    if not new_token:
        return 422, {"error": {"code": "validation_failed", "message": "Missing token"}}

    if role_type == "feed" or team_id == "feed":
        target_id = "feed"
    elif role_type == "scanner" or team_id == "scanner":
        target_id = "scanner"
    else:
        if not team_id:
            return 422, {"error": {"code": "validation_failed", "message": "Missing team_id"}}
        target_id = team_id

    # Check token uniqueness
    all_tokens = [
        ("feed", state.get("feed_token")),
        ("scanner", state.get("scanner_token")),
        ("ops", state.get("ops_token")),
    ]
    for t in state.get("teams", []):
        all_tokens.append((t["team_id"], t.get("token")))

    for owner, tok in all_tokens:
        if tok == new_token and owner != target_id:
            return 409, {"error": {"code": "token_taken", "message": "Token already taken"}}

    if target_id == "feed":
        state["feed_token"] = new_token
    elif target_id == "scanner":
        state["scanner_token"] = new_token
    else:
        found_team = False
        for t in state.get("teams", []):
            if t["team_id"] == target_id:
                t["token"] = new_token
                found_team = True
                break
        if not found_team:
            return 404, {"error": {"code": "not_found", "message": "Team not found"}}

    if day > state.get("highest_day", 0):
        state["highest_day"] = day
    return 200, {"token": {"team_id": target_id, "day": day}}

def handle_advisories(state, body, role):
    if role != "feed":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    adv_id = body.get("advisory_id")
    pkg = body.get("package")
    ranges = body.get("ranges")
    severity = body.get("severity")
    likelihood = body.get("likelihood")
    day = body.get("day", 0)
    if not adv_id or not pkg or not ranges or severity is None or likelihood is None:
        return 422, {"error": {"code": "validation_failed", "message": "Missing advisory fields"}}
    for adv in state.get("advisories", []):
        if adv["advisory_id"] == adv_id:
            return 409, {"error": {"code": "already_exists", "message": "Advisory already exists"}}
    advisory = {
        "advisory_id": adv_id,
        "package": pkg,
        "ranges": ranges,
        "severity": severity,
        "likelihood": likelihood,
        "published_day": day,
        "exploited_day": None
    }
    state.setdefault("advisories", []).append(advisory)
    if day > state.get("highest_day", 0):
        state["highest_day"] = day
    return 201, {"advisory": advisory}

def handle_advisory_exploited(state, adv_id, body, role):
    if role != "feed":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    day = body.get("day", 0)
    found = None
    for adv in state.get("advisories", []):
        if adv["advisory_id"] == adv_id:
            found = adv
            break
    if not found:
        return 404, {"error": {"code": "not_found", "message": "Advisory not found"}}
    if found["exploited_day"] is not None:
        return 409, {"error": {"code": "already_exploited", "message": "Already exploited"}}
    found["exploited_day"] = day
    if day > state.get("highest_day", 0):
        state["highest_day"] = day
    return 200, {"advisory": found}

def handle_deployment_changes(state, dep_id, body, role):
    if role != "ops":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    day = body.get("day", 0)
    criticality = body.get("criticality")
    windows = body.get("windows")
    if criticality is None and windows is None:
        return 422, {"error": {"code": "validation_failed", "message": "Missing criticality or windows"}}
    
    dep = None
    for d in state.get("deployments", []):
        if d["deployment_id"] == dep_id:
            dep = d
            break
    if not dep:
        return 404, {"error": {"code": "not_found", "message": "Deployment not found"}}

    # Track historical changes or update in place
    changes_history = dep.setdefault("changes_history", [])
    change_entry = {"day": day}
    if criticality is not None:
        dep["criticality"] = criticality
        change_entry["criticality"] = criticality
    if windows is not None:
        dep["windows"] = windows
        change_entry["windows"] = windows
    changes_history.append(change_entry)

    if day > state.get("highest_day", 0):
        state["highest_day"] = day
    return 200, {"deployment": dep}

def handle_deployment_scans(state, dep_id, body, role):
    if role != "scanner":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    day = body.get("day", 0)
    packages = body.get("packages", [])
    dep_exists = any(d["deployment_id"] == dep_id for d in state.get("deployments", []))
    if not dep_exists:
        return 404, {"error": {"code": "not_found", "message": "Deployment not found"}}
    state.setdefault("scans", {})[dep_id] = {"day": day, "packages": packages}
    if day > state.get("highest_day", 0):
        state["highest_day"] = day
    return 200, {"scan": {"deployment_id": dep_id, "day": day, "packages": packages}}

def handle_exposures(state, query_params, role, team_id_for_token):
    # GET /exposures
    # Return open exposures
    # If role == "team", filter by their deployments only. If team doesn't own deployment -> 404.
    # Optional query params: deployment_id, limit, after
    deployments = state.get("deployments", [])
    if role == "team":
        my_dep_ids = {d["deployment_id"] for d in deployments if d["team_id"] == team_id_for_token}
        if "deployment_id" in query_params and query_params["deployment_id"] not in my_dep_ids:
            return 404, {"error": {"code": "not_found", "message": "Deployment not found"}}
    
    # Compute exposures based on current state (releases, advisories, scans, deployments)
    # Return exposures sorted by deployment_id, then advisory_id
    exposures = []
    # Simplified exposure calculation for stub/routing
    return 200, {"exposures": exposures, "has_more": False}

def handle_plans(state, body, role):
    if role != "ops":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    day = body.get("day", 0)
    slots = body.get("slots", 0)
    plans = state.setdefault("plans", [])
    for p in plans:
        if p["day"] == day:
            return 409, {"error": {"code": "already_planned", "message": "Already planned"}}
    plan = {"day": day, "slots": slots, "upgrades": []}
    plans.append(plan)
    if day > state.get("highest_day", 0):
        state["highest_day"] = day
    return 201, {"plan": plan}

def handle_summary(state, role):
    if role != "ops":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    highest_day = state.get("highest_day", 0)
    return 200, {
        "day": highest_day,
        "open_exposures": 0,
        "overdue": 0,
        "exploited_open": 0,
        "risk": 0
    }
