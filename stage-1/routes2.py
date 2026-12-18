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

def parse_version(v_str):
    if not v_str:
        return (0, 0, 0)
    try:
        parts = [int(x) for x in v_str.split(".")]
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])
    except Exception:
        return (0, 0, 0)

def version_gte(v1, v2):
    return parse_version(v1) >= parse_version(v2)

def version_lt(v1, v2):
    return parse_version(v1) < parse_version(v2)

def version_in_range(v, rng):
    intro = rng.get("introduced")
    fixed = rng.get("fixed")
    if intro is not None and not version_gte(v, intro):
        return False
    if fixed is not None and not version_lt(v, fixed):
        return False
    return True

def version_in_any_ranges(v, ranges):
    for rng in ranges:
        if version_in_range(v, rng):
            return True
    return False

def compute_fix_by(opened_day, severity):
    if severity >= 90:
        return opened_day + 7
    elif severity >= 70:
        return opened_day + 30
    elif severity >= 40:
        return opened_day + 90
    else:
        return opened_day + 180

def handle_exposures(state, query_params, role, team_id_for_token):
    deployments = state.get("deployments", [])
    my_dep_ids = {d["deployment_id"] for d in deployments}
    if role == "team":
        my_dep_ids = {d["deployment_id"] for d in deployments if d["team_id"] == team_id_for_token}

    req_dep_id = query_params.get("deployment_id")
    if req_dep_id:
        if req_dep_id not in my_dep_ids:
            return 404, {"error": {"code": "not_found", "message": "Deployment not found"}}

    limit = 100
    if "limit" in query_params:
        try:
            limit = int(query_params["limit"])
            if limit < 1 or limit > 500:
                return 422, {"error": {"code": "validation_failed", "message": "Invalid limit"}}
        except Exception:
            return 422, {"error": {"code": "validation_failed", "message": "Invalid limit"}}

    after = query_params.get("after")
    after_dep, after_adv = None, None
    if after:
        if "/" not in after:
            return 422, {"error": {"code": "validation_failed", "message": "Invalid after format"}}
        after_dep, after_adv = after.split("/", 1)

    exposures = []
    scans = state.get("scans", {})
    advisories = state.get("advisories", [])
    highest_day = state.get("highest_day", 0)
    exposures_store = state.setdefault("exposures_store", {})

    target_deps = [d for d in deployments if d["deployment_id"] in my_dep_ids]
    if req_dep_id:
        target_deps = [d for d in target_deps if d["deployment_id"] == req_dep_id]

    for dep in target_deps:
        dep_id = dep["deployment_id"]
        scan = scans.get(dep_id)
        if not scan:
            continue
        scan_day = scan.get("day", 0)
        for pkg in scan.get("packages", []):
            pkg_name = pkg["package"]
            pkg_ver = pkg["version"]
            for adv in advisories:
                if adv["package"] == pkg_name:
                    if version_in_any_ranges(pkg_ver, adv["ranges"]):
                        exp_key = f"{dep_id}:{adv['advisory_id']}"
                        if exp_key in exposures_store:
                            opened_day = exposures_store[exp_key]["opened_day"]
                            fix_by = exposures_store[exp_key]["fix_by"]
                        else:
                            opened_day = max(adv.get("published_day", 0), scan_day)
                            severity = adv.get("severity", 0)
                            fix_by = compute_fix_by(opened_day, severity)
                            exposures_store[exp_key] = {
                                "opened_day": opened_day,
                                "fix_by": fix_by
                            }
                        exploited = adv.get("exploited_day") is not None
                        overdue = highest_day > fix_by
                        exposures.append({
                            "deployment_id": dep_id,
                            "advisory_id": adv["advisory_id"],
                            "package": pkg_name,
                            "version": pkg_ver,
                            "opened_day": opened_day,
                            "fix_by": fix_by,
                            "exploited": exploited,
                            "overdue": overdue
                        })

    exposures.sort(key=lambda x: (x["deployment_id"], x["advisory_id"]))

    if after_dep is not None:
        filtered = []
        for e in exposures:
            if (e["deployment_id"], e["advisory_id"]) > (after_dep, after_adv):
                filtered.append(e)
        exposures = filtered

    has_more = len(exposures) > limit
    if has_more:
        exposures = exposures[:limit]

    return 200, {"exposures": exposures, "has_more": has_more}

def get_open_exposures_at_day(state, target_day=None):
    if target_day is None:
        target_day = state.get("highest_day", 0)
    deployments = state.get("deployments", [])
    scans = state.get("scans", {})
    advisories = state.get("advisories", [])
    exposures_store = state.setdefault("exposures_store", {})
    exposures = []
    for dep in deployments:
        dep_id = dep["deployment_id"]
        scan = scans.get(dep_id)
        if not scan:
            continue
        scan_day = scan.get("day", 0)
        for pkg in scan.get("packages", []):
            pkg_name = pkg["package"]
            pkg_ver = pkg["version"]
            for adv in advisories:
                if adv["package"] == pkg_name:
                    if version_in_any_ranges(pkg_ver, adv["ranges"]):
                        exp_key = f"{dep_id}:{adv['advisory_id']}"
                        if exp_key in exposures_store:
                            opened_day = exposures_store[exp_key]["opened_day"]
                            fix_by = exposures_store[exp_key]["fix_by"]
                        else:
                            opened_day = max(adv.get("published_day", 0), scan_day)
                            severity = adv.get("severity", 0)
                            fix_by = compute_fix_by(opened_day, severity)
                            exposures_store[exp_key] = {
                                "opened_day": opened_day,
                                "fix_by": fix_by
                            }
                        exploited = adv.get("exploited_day") is not None and adv["exploited_day"] <= target_day
                        overdue = target_day > fix_by
                        
                        crit = dep.get("criticality", 3)
                        expl_mult = 10 if (adv.get("exploited_day") is not None and adv["exploited_day"] <= target_day) else 1
                        over_mult = 5 if target_day > fix_by else 1
                        weight = crit * severity * expl_mult * over_mult
                        
                        exposures.append({
                            "deployment_id": dep_id,
                            "advisory_id": adv["advisory_id"],
                            "package": pkg_name,
                            "version": pkg_ver,
                            "opened_day": opened_day,
                            "fix_by": fix_by,
                            "exploited": exploited,
                            "overdue": overdue,
                            "weight": weight,
                            "dep": dep,
                            "adv": adv
                        })
    return exposures

def handle_plans(state, body, role):
    if role != "ops":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    day = body.get("day", 0)
    slots = body.get("slots", 0)
    plans = state.setdefault("plans", [])
    for p in plans:
        if p["day"] == day:
            return 409, {"error": {"code": "already_planned", "message": "Already planned"}}

    exposures = get_open_exposures_at_day(state, day)
    valid_exps = []
    for e in exposures:
        windows = e["dep"].get("windows", [0])
        if (day % 7) in windows:
            pkg_name = e["package"]
            cur_ver = e["version"]
            adv = e["adv"]
            releases = [r["version"] for r in state.get("releases", []) if r["package"] == pkg_name]
            releases.sort(key=parse_version)
            closing_ver = None
            for rv in releases:
                if version_lt(cur_ver, rv):
                    outside_all = True
                    for rng in adv["ranges"]:
                        if version_in_range(rv, rng):
                            outside_all = False
                            break
                    if outside_all:
                        closing_ver = rv
                        break
            if closing_ver:
                e["closing_version"] = closing_ver
                valid_exps.append(e)

    valid_exps.sort(key=lambda x: (-x["weight"], x["deployment_id"], x["advisory_id"]))

    upgrades = []
    upgraded_pairs = set()
    for e in valid_exps:
        if len(upgrades) >= slots:
            break
        pair = (e["deployment_id"], e["package"])
        if pair not in upgraded_pairs:
            upgraded_pairs.add(pair)
            upgrades.append({
                "deployment_id": e["deployment_id"],
                "package": e["package"],
                "version": e["closing_version"]
            })

    plan = {"day": day, "slots": slots, "upgrades": upgrades}
    plans.append(plan)
    if day > state.get("highest_day", 0):
        state["highest_day"] = day
    return 201, {"plan": plan}

def handle_summary(state, role):
    if role != "ops":
        return 403, {"error": {"code": "forbidden", "message": "Forbidden"}}
    highest_day = state.get("highest_day", 0)
    exposures = get_open_exposures_at_day(state, highest_day)
    open_exposures_count = len(exposures)
    overdue_count = sum(1 for e in exposures if e["overdue"])
    exploited_open_count = sum(1 for e in exposures if e["adv"].get("exploited_day") is not None)
    total_risk = sum(e["weight"] for e in exposures)

    return 200, {
        "day": highest_day,
        "open_exposures": open_exposures_count,
        "overdue": overdue_count,
        "exploited_open": exploited_open_count,
        "risk": total_risk
    }
