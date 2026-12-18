import os
import json
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
import routes2

STATE_FILE = "state.json"

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "teams": [],
        "deployments": [],
        "feed_token": "",
        "scanner_token": "",
        "ops_token": "",
        "highest_day": 0,
        "releases": [],
        "advisories": [],
        "scans": {},
        "plans": []
    }

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)

class ExposureHandler(BaseHTTPRequestHandler):
    def send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status, code, message):
        self.send_json(status, {"error": {"code": code, "message": message}})

    def do_GET(self):
        parsed_path = self.path.split("?")
        path = parsed_path[0]
        query_str = parsed_path[1] if len(parsed_path) > 1 else ""
        query_params = {}
        if query_str:
            for part in query_str.split("&"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    query_params[k] = v

        if path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
            return

        # Auth check for GET /exposures and GET /summary and GET /advisories/{id}
        auth = self.headers.get("Authorization", "")
        token = auth.replace("Bearer ", "").strip()
        state = load_state()

        if not token:
            self.send_error_json(401, "unauthenticated", "Missing token")
            return

        role = None
        team_id_for_token = None
        if token == state.get("feed_token"):
            role = "feed"
        elif token == state.get("scanner_token"):
            role = "scanner"
        elif token == state.get("ops_token"):
            role = "ops"
        else:
            for t in state.get("teams", []):
                if t.get("token") == token:
                    role = "team"
                    team_id_for_token = t.get("team_id")
                    break
        if not role:
            self.send_error_json(401, "unauthenticated", "Unknown token")
            return

        if path == "/exposures":
            status, resp = routes2.handle_exposures(state, query_params, role, team_id_for_token)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                self.send_json(status, resp)
            return

        elif path == "/summary":
            status, resp = routes2.handle_summary(state, role)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                self.send_json(status, resp)
            return

        elif path.startswith("/deployments/"):
            dep_id = path.split("/")[2]
            dep = None
            for d in state.get("deployments", []):
                if d["deployment_id"] == dep_id:
                    dep = d
                    break
            if not dep:
                self.send_error_json(404, "not_found", "Deployment not found")
                return
            if role == "team" and dep.get("team_id") != team_id_for_token:
                self.send_error_json(404, "not_found", "Deployment not found")
                return
            elif role not in ("ops", "team"):
                self.send_error_json(403, "forbidden", "Forbidden")
                return
            scan = state.get("scans", {}).get(dep_id, {})
            packages = scan.get("packages", [])
            last_scan_day = scan.get("day", None)
            resp_dep = {
                "deployment_id": dep["deployment_id"],
                "team_id": dep["team_id"],
                "criticality": dep.get("criticality", 3),
                "windows": dep.get("windows", [0]),
                "packages": packages,
                "last_scan_day": last_scan_day
            }
            self.send_json(200, {"deployment": resp_dep})
            return

        elif path.startswith("/advisories/"):
            advisory_id = path.split("/")[2]
            if role != "ops":
                self.send_error_json(403, "forbidden", "Forbidden")
                return
            for adv in state.get("advisories", []):
                if adv["advisory_id"] == advisory_id:
                    self.send_json(200, {"advisory": adv})
                    return
            self.send_error_json(404, "not_found", "Advisory not found")
            return

        else:
            self.send_error_json(404, "not_found", "Not found")

    def do_POST(self):
        path = self.path.split("?")[0]
        content_length = int(self.headers.get("Content-Length", 0))
        body_data = self.rfile.read(content_length) if content_length > 0 else b""
        try:
            body = json.loads(body_data.decode("utf-8")) if body_data else {}
        except Exception:
            self.send_error_json(422, "validation_failed", "Invalid JSON")
            return

        if path == "/_test/reset":
            if not isinstance(body, dict):
                self.send_error_json(422, "validation_failed", "Invalid body")
                return
            state = {
                "teams": body.get("teams", []),
                "deployments": body.get("deployments", []),
                "feed_token": body.get("feed_token", ""),
                "scanner_token": body.get("scanner_token", ""),
                "ops_token": body.get("ops_token", ""),
                "highest_day": 0,
                "releases": [],
                "advisories": [],
                "scans": {},
                "plans": []
            }
            save_state(state)
            self.send_response(204)
            self.end_headers()
            return

        elif path == "/_test/export":
            state = load_state()
            self.send_json(200, state)
            return

        elif path == "/_test/import":
            if not isinstance(body, dict):
                self.send_error_json(422, "validation_failed", "Invalid body")
                return
            save_state(body)
            self.send_response(204)
            self.end_headers()
            return

        # Check idempotency header (Section 12 requirement if specified, or skip if optional for now)
        idempotency_key = self.headers.get("Idempotency-Key")

        # Check authentication for other endpoints
        auth = self.headers.get("Authorization", "")
        token = auth.replace("Bearer ", "").strip()
        state = load_state()

        if not token:
            self.send_error_json(401, "unauthenticated", "Missing token")
            return

        role = None
        team_id_for_token = None
        if token == state.get("feed_token"):
            role = "feed"
        elif token == state.get("scanner_token"):
            role = "scanner"
        elif token == state.get("ops_token"):
            role = "ops"
        else:
            for t in state.get("teams", []):
                if t.get("token") == token:
                    role = "team"
                    team_id_for_token = t.get("team_id")
                    break
        if not role:
            self.send_error_json(401, "unauthenticated", "Unknown token")
            return

        if isinstance(body, dict) and "day" in body:
            day = body["day"]
            if not isinstance(day, int) or day < 0:
                self.send_error_json(422, "validation_failed", "Invalid day")
                return
            if day < state.get("highest_day", 0):
                self.send_error_json(409, "stale_time", "Stale time")
                return

        if path == "/releases":
            if role != "feed":
                self.send_error_json(403, "forbidden", "Forbidden")
                return
            pkg = body.get("package")
            ver = body.get("version")
            day = body.get("day", 0)
            if not pkg or not ver:
                self.send_error_json(422, "validation_failed", "Missing package or version")
                return
            for rel in state["releases"]:
                if rel["package"] == pkg and rel["version"] == ver:
                    self.send_error_json(409, "already_released", "Already released")
                    return
            release = {"package": pkg, "version": ver, "day": day}
            state["releases"].append(release)
            if day > state.get("highest_day", 0):
                state["highest_day"] = day
            save_state(state)
            self.send_json(201, {"release": release})
            return

        elif path == "/advisories":
            status, resp = routes2.handle_advisories(state, body, role)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                save_state(state)
                self.send_json(status, resp)
            return

        elif path.startswith("/advisories/") and path.endswith("/exploited"):
            adv_id = path.split("/")[2]
            status, resp = routes2.handle_advisory_exploited(state, adv_id, body, role)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                save_state(state)
                self.send_json(status, resp)
            return

        elif path.startswith("/deployments/") and path.endswith("/changes"):
            dep_id = path.split("/")[2]
            status, resp = routes2.handle_deployment_changes(state, dep_id, body, role)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                save_state(state)
                self.send_json(status, resp)
            return

        elif path.startswith("/deployments/") and path.endswith("/scans"):
            dep_id = path.split("/")[2]
            status, resp = routes2.handle_deployment_scans(state, dep_id, body, role)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                save_state(state)
                self.send_json(status, resp)
            return

        elif path == "/tokens":
            status, resp = routes2.handle_tokens(state, body, role)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                save_state(state)
                self.send_json(status, resp)
            return

        elif path == "/plans":
            status, resp = routes2.handle_plans(state, body, role)
            if status >= 400:
                self.send_error_json(status, resp["error"]["code"], resp["error"]["message"])
            else:
                save_state(state)
                self.send_json(status, resp)
            return

        else:
            self.send_error_json(404, "not_found", "Not found")

def run():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), ExposureHandler)
    print(f"Starting server on port {port}...")
    server.serve_forever()

if __name__ == "__main__":
    run()
