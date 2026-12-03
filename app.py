"""Run the complete Flask version: python app.py, then open localhost:5000.

The hosted edition runs queue_engine.py through Pyodide. This local edition
also uses those same Python functions on the server. SQLite keeps the queue
after restarting. Authentication and validation are performed on the server.
"""
from pathlib import Path
import hashlib
import json
import os
import secrets
import sqlite3
import sys
import time

BASE = Path(__file__).resolve().parent
if (BASE / ".python_deps").exists():
    sys.path.insert(0, str(BASE / ".python_deps"))
from flask import Flask, jsonify, request, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from queue_engine import initial_state, transition, queue_view, upgrade_demo


def create_app(database_path=None, supervisor_password=None):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 16384
    database = str(database_path or os.environ.get("CAFETERIA_DB", BASE / "cafeteria.sqlite3"))
    password = supervisor_password or os.environ.get("CAFETERIA_PASSWORD")
    if not password:
        password_file = BASE / ".supervisor_password"
        if password_file.exists():
            password = password_file.read_text().strip()
        else:
            password = secrets.token_urlsafe(18)
            password_file.write_text(password)
            password_file.chmod(0o600)
            print("Local supervisor password:", password, flush=True)
            print("Saved in .supervisor_password. Keep it private.", flush=True)
    password_hash = generate_password_hash(password)

    def connect():
        connection = sqlite3.connect(database, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    with connect() as db:
        db.executescript((BASE / "drizzle/0000_queue.sql").read_text())

    def stamp():
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def get_state(db):
        db.execute("INSERT OR IGNORE INTO queue_state (id, body, revision, updated_at) VALUES (1, ?, 0, ?)", (json.dumps(initial_state()), stamp()))
        row = db.execute("SELECT body, revision, updated_at FROM queue_state WHERE id=1").fetchone()
        old_state = json.loads(row["body"])
        upgraded = upgrade_demo(old_state)
        if upgraded != old_state:
            db.execute("UPDATE queue_state SET body=?, revision=revision+1, updated_at=? WHERE id=1 AND revision=?", (json.dumps(upgraded), stamp(), row["revision"]))
            row = db.execute("SELECT body, revision, updated_at FROM queue_state WHERE id=1").fetchone()
        return {"state": json.loads(row["body"]), "revision": row["revision"], "updated_at": row["updated_at"]}

    def token_hash(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def is_staff(db):
        token = request.cookies.get("cafeteria_staff", "")
        row = db.execute("SELECT expires FROM staff_sessions WHERE token_hash=?", (token_hash(token),)).fetchone()
        return bool(row and row["expires"] > time.time())

    @app.before_request
    def protect_writes():
        if request.method == "POST":
            if request.headers.get("X-Cafeteria-Request") != "1" or not request.is_json:
                return jsonify(error="This request is not allowed."), 403
            if not isinstance(request.get_json(silent=True), dict):
                return jsonify(error="The information must be an object."), 400
            origin = request.headers.get("Origin")
            if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
                return jsonify(error="This request is not allowed."), 403

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/state")
    def state():
        with connect() as db:
            return jsonify(get_state(db))

    @app.get("/api/view")
    def view():
        try:
            with connect() as db:
                return jsonify(queue_view(get_state(db)["state"], request.args.get("class", "")))
        except ValueError as error:
            return jsonify(error=str(error)), 400

    @app.get("/api/session")
    def session():
        with connect() as db:
            return jsonify(authenticated=is_staff(db))

    @app.post("/api/login")
    def login():
        data = request.get_json(silent=True) or {}
        supplied = data.get("password", "")
        if not isinstance(supplied, str) or len(supplied) > 128:
            return jsonify(error="Incorrect supervisor password."), 401
        key = token_hash(request.remote_addr or "local")
        now = time.time()
        with connect() as db:
            db.execute("DELETE FROM login_attempts WHERE reset_at <= ?", (now,))
            row = db.execute("SELECT attempts FROM login_attempts WHERE attempt_key=?", (key,)).fetchone()
            if row and row["attempts"] >= 5:
                return jsonify(error="Too many attempts. Try again in 10 minutes."), 429
            if not check_password_hash(password_hash, supplied):
                db.execute("INSERT INTO login_attempts VALUES (?, 1, ?) ON CONFLICT(attempt_key) DO UPDATE SET attempts=attempts+1", (key, now + 600))
                return jsonify(error="Incorrect supervisor password."), 401
            db.execute("DELETE FROM login_attempts WHERE attempt_key=?", (key,))
            db.execute("DELETE FROM staff_sessions WHERE expires <= ?", (now,))
            token = secrets.token_urlsafe(32)
            db.execute("INSERT INTO staff_sessions VALUES (?, ?)", (token_hash(token), now + 7200))
        response = jsonify(authenticated=True)
        response.set_cookie("cafeteria_staff", token, httponly=True, secure=request.is_secure, samesite="Strict", max_age=7200)
        return response

    @app.post("/api/logout")
    def logout():
        with connect() as db:
            db.execute("DELETE FROM staff_sessions WHERE token_hash=?", (token_hash(request.cookies.get("cafeteria_staff", "")),))
        response = jsonify(authenticated=False)
        response.delete_cookie("cafeteria_staff", samesite="Strict")
        return response

    @app.post("/api/update")
    def update():
        data = request.get_json(silent=True) or {}
        with connect() as db:
            if not is_staff(db):
                return jsonify(error="Sign in as the supervisor to change the queue."), 401
            record = get_state(db)
            if type(data.get("revision")) is not int or data["revision"] != record["revision"]:
                return jsonify(error="The queue changed in another window. Check it and try again."), 409
            try:
                new_state = transition(record["state"], data.get("action"), data.get("payload"))
            except (ValueError, TypeError, AttributeError) as error:
                return jsonify(error=str(error)), 400
            updated = stamp()
            cursor = db.execute("UPDATE queue_state SET body=?, revision=revision+1, updated_at=? WHERE id=1 AND revision=?", (json.dumps(new_state), updated, record["revision"]))
            if cursor.rowcount != 1:
                return jsonify(error="The queue changed in another window. Check it and try again."), 409
            return jsonify(state=new_state, revision=record["revision"]+1, updated_at=updated)

    @app.get("/")
    def home():
        return send_from_directory(BASE / "web", "index.html")

    @app.get("/queue_engine.py")
    @app.get("/app.py")
    def python_source():
        return send_from_directory(BASE, request.path.lstrip("/"), mimetype="text/plain")

    @app.get("/<path:filename>")
    def assets(filename):
        return send_from_directory(BASE / "web", filename)

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="The information is too long."), 413

    return app


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Cafeteria Queue local server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "5000")))
    args, _ = parser.parse_known_args()
    create_app().run(host=args.host, port=args.port, debug=False)
