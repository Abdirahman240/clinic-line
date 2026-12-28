"""The web side: pages for patients and staff.

Run it with:  python app.py
"""

import hmac
import os
import secrets
import socket
import threading
import time
import webbrowser
from functools import wraps
from pathlib import Path

import segno
from flask import (
    Flask, abort, jsonify, make_response, redirect, render_template, request, session, url_for,
)

from line import Line, LineError

HERE = Path(__file__).parent
PORT = int(os.environ.get("PORT", 8000))
MAX_PIN_TRIES = 8  # per minute


def lan_address():
    """This computer's address on the Wi-Fi, so phones can reach it."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # picks a network card, sends nothing
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def create_app(db_path=None, staff_pin=None, public_url=None):
    app = Flask(__name__)
    app.secret_key = secrets.token_bytes(32)  # new each start, so staff sign in again
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict")

    line = Line(db_path or HERE / "line.db")
    pin = staff_pin or os.environ.get("STAFF_PIN") or f"{secrets.randbelow(10**6):06d}"
    public_url = (
        public_url or os.environ.get("PUBLIC_URL") or f"http://{lan_address()}:{PORT}"
    ).rstrip("/")
    app.config.update(STAFF_PIN=pin, PUBLIC_URL=public_url)
    app.extensions["line"] = line
    wrong_tries = []

    # ---- patients ------------------------------------------------------

    @app.get("/")
    def welcome():
        # Scanning the code twice brings you back to your own number.
        ticket = line.patient_view(request.cookies.get("ticket", ""))
        if ticket and ticket["status"] in ("waiting", "called"):
            return redirect(url_for("patient", token=request.cookies["ticket"]))
        return render_template("join.html", waiting=line.count_waiting())

    @app.post("/join")
    def join():
        ticket = line.patient_view(request.cookies.get("ticket", ""))
        if ticket and ticket["status"] in ("waiting", "called"):
            return redirect(url_for("patient", token=request.cookies["ticket"]), 303)
        try:
            token = line.join()
        except LineError as problem:
            return render_template("join.html", waiting=line.count_waiting(), problem=problem), 503
        reply = make_response(redirect(url_for("patient", token=token), 303))
        reply.set_cookie("ticket", token, max_age=60 * 60 * 16, httponly=True, samesite="Lax")
        return reply

    @app.get("/t/<token>")
    def patient(token):
        view = line.patient_view(token)
        if view is None:
            return render_template("gone.html"), 404
        return render_template("patient.html", token=token, view=view)

    @app.get("/api/t/<token>")
    def patient_state(token):
        view = line.patient_view(token)
        return jsonify(view) if view else (jsonify(error="gone"), 404)

    patient_actions = {
        "step-out": line.step_out,
        "back": line.come_back,
        "coming": line.coming,
        "leave": line.leave,
    }

    @app.post("/api/t/<token>/<action>")
    def patient_action(token, action):
        if action not in patient_actions:
            abort(404)
        problem = None
        try:
            patient_actions[action](token)
        except LineError as error:
            problem = str(error)
        view = line.patient_view(token)
        if view is None:
            return jsonify(error="gone"), 404
        return jsonify(view | {"problem": problem})

    # ---- staff ---------------------------------------------------------

    def staff_only(handler):
        @wraps(handler)
        def checked(*args, **kwargs):
            if session.get("staff"):
                return handler(*args, **kwargs)
            if request.path.startswith("/api/"):
                return jsonify(error="signed out"), 401
            return redirect(url_for("sign_in"))
        return checked

    @app.route("/staff/sign-in", methods=["GET", "POST"])
    def sign_in():
        if request.method == "GET":
            return render_template("sign_in.html")
        now = time.time()
        wrong_tries[:] = [t for t in wrong_tries if now - t < 60]
        if len(wrong_tries) >= MAX_PIN_TRIES:
            return render_template(
                "sign_in.html", problem="Too many tries. Wait a minute, then try again."), 429
        if hmac.compare_digest(request.form.get("pin", "").strip().encode(), pin.encode()):
            session["staff"] = True
            return redirect(url_for("staff"), 303)
        wrong_tries.append(now)
        return render_template(
            "sign_in.html",
            problem="That PIN doesn't match. It's shown in the window where the app is running."), 403

    @app.get("/staff")
    @staff_only
    def staff():
        return render_template("staff.html")

    @app.get("/api/staff")
    @staff_only
    def staff_state():
        return jsonify(line.staff_view())

    @app.post("/api/staff/<action>")
    @staff_only
    def staff_action(action):
        sent = request.get_json(silent=True) or {}
        ticket_id, notice, problem = sent.get("id"), None, None
        try:
            if action == "call":
                number = line.call(sent.get("room"), ticket_id)
                notice = f"Called number {number} to {sent['room']}."
            elif action == "add":
                view = line.patient_view(line.join(has_phone=False))
                notice = f"Added number {view['number']}. Give them that number on paper."
            elif action == "demo":
                for _ in range(5):
                    line.join()
                notice = "Added 5 made-up patients."
            elif action == "reset":
                line.reset()
                notice = "The line is empty. Numbers start again at 1."
            elif action in ("done", "did-not-come", "remove", "put-back"):
                getattr(line, action.replace("-", "_"))(ticket_id)
            else:
                abort(404)
        except LineError as error:
            problem = str(error)
        return jsonify(line.staff_view() | {"notice": notice, "problem": problem})

    @app.get("/sign")
    def sign():
        code = segno.make(public_url + "/", error="m")
        return render_template(
            "sign.html", address=public_url,
            qr=code.svg_inline(scale=1, border=0, omitsize=True, dark="#14213d"))

    @app.after_request
    def no_stale_pages(response):
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    return app


if __name__ == "__main__":
    app = create_app()
    url = app.config["PUBLIC_URL"]
    print(f"""
  The line is running.

  Staff screen   http://localhost:{PORT}/staff
  Staff PIN      {app.config['STAFF_PIN']}
  QR sign        http://localhost:{PORT}/sign
  Patients       {url}   (phones must be on the same Wi-Fi)

  Made-up patients only. Press Ctrl+C to stop.
""", flush=True)
    if os.environ.get("OPEN_BROWSER"):  # set by start.bat and start.sh
        for wait, page in ((1.5, "/"), (2.5, "/staff")):
            threading.Timer(wait, webbrowser.open, [f"http://localhost:{PORT}{page}"]).start()
    app.run(host="0.0.0.0", port=PORT, threaded=True)
