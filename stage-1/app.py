import os
import json
import re
from http.server import HTTPServer, BaseHTTPRequestHandler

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
        "scans": {}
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
        path = self.path.split("?")[0]
        if path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
            return
        elif path.startswith("/advisories/"):
            advisory_id = path.split("/")[2]
            state = load_state()
            auth = self.headers.get("Authorization", "")
            token = auth.replace("Bearer ", "").strip()
            if token != state.get("ops_token"):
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
        body_data = self.wfile.read(content_length) if content_length > 0 else b""
        try:
            body = json.loads(body_data.decode("utf-8")) if body_data else {}
        except Exception:
            self.send_error_json(422, "validation_failed", "Invalid JSON")
            return

        if path == "/_test/reset":
            # Expected body: teams, deployments, feed_token, scanner_token, ops_token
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
                "scans": {}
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

        # Check authentication for other endpoints
        auth = self.headers.get("Authorization", "")
        token = auth.replace("Bearer ", "").strip()
        state = load_state()

        if not token:
            self.send_error_json(401, "unauthenticated", "Missing token")
            return

        # Determine role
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

        # Check day and stale_time if day is in body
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
            if role != "feed":
                self.send_error_json(403, "forbidden", "Forbidden")
                return
            adv_id = body.get("advisory_id")
            pkg = body.get("package")
            ranges = body.get("ranges")
            severity = body.get("severity")
            likelihood = body.get("likelihood")
            day = body.get("day", 0)
            if not adv_id or not pkg or not ranges:
                self.send_error_json(422, "validation_failed", "Missing advisory fields")
                return
            for adv in state["advisories"]:
                if adv["advisory_id"] == adv_id:
                    self.send_error_json(409, "already_exists", "Advisory already exists")
                    return
            advisory = {
                "advisory_id": adv_id,
                "package": pkg,
                "ranges": ranges,
                "severity": severity,
                "likelihood": likelihood,
                "published_day": day,
                "exploited_day": None
            }
            state["advisories"].append(advisory)
            if day > state.get("highest_day", 0):
                state["highest_day"] = day
            save_state(state)
            self.send_json(201, {"advisory": advisory})
            return

        elif path.startswith("/advisories/") and path.endswith("/exploited"):
            if role != "feed":
                self.send_error_json(403, "forbidden", "Forbidden")
                return
            adv_id = path.split("/")[2]
            day = body.get("day", 0)
            found = None
            for adv in state["advisories"]:
                if adv["advisory_id"] == adv_id:
                    found = adv
                    break
            if not found:
                self.send_error_json(404, "not_found", "Advisory not found")
                return
            if found["exploited_day"] is not None:
                self.send_error_json(409, "already_exploited", "Already exploited")
                return
            found["exploited_day"] = day
            if day > state.get("highest_day", 0):
                state["highest_day"] = day
            save_state(state)
            self.send_json(200, {"advisory": found})
            return

        elif path.startswith("/deployments/") and path.endswith("/scans"):
            if role != "scanner":
                self.send_error_json(403, "forbidden", "Forbidden")
                return
            dep_id = path.split("/")[2]
            day = body.get("day", 0)
            packages = body.get("packages", [])
            # Check if deployment exists
            dep_exists = any(d["deployment_id"] == dep_id for d in state["deployments"])
            if not dep_exists:
                self.send_error_json(404, "not_found", "Deployment not found")
                return
            state["scans"][dep_id] = {"day": day, "packages": packages}
            if day > state.get("highest_day", 0):
                state["highest_day"] = day
            save_state(state)
            self.send_json(200, {"scan": {"deployment_id": dep_id, "day": day, "packages": packages}})
            return

        elif path == "/tokens":
            if role != "ops":
                self.send_error_json(403, "forbidden", "Forbidden")
                return
            team_id = body.get("team_id")
            new_token = body.get("token")
            day = body.get("day", 0)
            role_type = body.get("role")
            if not team_id or not new_token:
                self.send_error_json(422, "validation_failed", "Missing team_id or token")
                return
            # Check team exists or role is feed/scanner
            # Check token uniqueness across all stored tokens
            all_tokens = [state.get("feed_token"), state.get("scanner_token"), state.get("ops_token")]
            for t in state.get("teams", []):
                all_tokens.append(t.get("token"))
            if new_token in all_tokens:
                self.send_error_json(409, "token_taken", "Token already taken")
                return

            if role_type == "feed":
                state["feed_token"] = new_token
            elif role_type == "scanner":
                state["scanner_token"] = new_token
            else:
                # Update team token
                found_team = False
                for t in state["teams"]:
                    if t["team_id"] == team_id:
                        t["token"] = new_token
                        found_team = True
                        break
                if not found_team:
                    self.send_error_json(404, "not_found", "Team not found")
                    return

            if day > state.get("highest_day", 0):
                state["highest_day"] = day
            save_state(state)
            self.send_json(200, {"token": {"team_id": team_id, "day": day}})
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
