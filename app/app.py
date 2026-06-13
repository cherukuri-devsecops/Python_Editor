from flask import Flask, render_template, request, redirect, session, jsonify
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix
import subprocess
import os
import platform
import time
import urllib.parse
from datetime import timedelta
import logging
import requests
import json
import re
import jwt

# ---------------- LOGGER ----------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
logger.info("Flask app initialized")

_secret_key = os.environ.get("SECRET_KEY")
if not _secret_key:
    raise RuntimeError("SECRET_KEY environment variable is required")
app.secret_key = _secret_key

# ---------------- SECURITY CONFIG ----------------
app.config.update(
    SESSION_COOKIE_SECURE=os.getenv("FLASK_ENV_HTTPS", "false").lower() == "true",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    WTF_CSRF_TIME_LIMIT=3600,
    WTF_CSRF_SSL_STRICT=False,
)

# CSRF protection
csrf = CSRFProtect(app)

# ---------------- RUNTIME CONFIG ----------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:0.5b")
EXECUTION_TIMEOUT = int(os.getenv("EXECUTION_TIMEOUT", "30"))
MAX_CODE_LENGTH = int(os.getenv("MAX_CODE_LENGTH", "10000"))
logger.info("Config | OLLAMA_URL=%s OLLAMA_MODEL=%s EXECUTION_TIMEOUT=%s MAX_CODE_LENGTH=%s",
            OLLAMA_URL, OLLAMA_MODEL, EXECUTION_TIMEOUT, MAX_CODE_LENGTH)

def extract_json(text):
    text = re.sub(r"```json|```", "", text)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except Exception as e:
            return {"fixed_code": "", "explanation": f"JSON parse error: {str(e)}"}
    return {"fixed_code": "", "explanation": "No valid JSON returned"}

def call_ollama_fix(code, error_output):
    prompt = f"""
Fix this Python code and return ONLY valid JSON with no extra text.

Code:
{code}

Error:
{error_output}

Return exactly this JSON format:
{{"fixed_code":"<the corrected python code>","explanation":"<brief explanation of what was wrong>"}}
"""
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0}
    }
    logger.info("Ollama | requesting fix | model=%s", OLLAMA_MODEL)
    try:
        resp = requests.post(OLLAMA_URL, headers={"Content-Type": "application/json"}, json=payload, timeout=60)
        if resp.status_code == 200:
            data = resp.json()
            content = data.get("response", "")
            parsed = extract_json(content)
            logger.info("Ollama | fix received | has_fixed_code=%s", bool(parsed.get("fixed_code") if parsed else False))
            return parsed or {"fixed_code": code, "explanation": content}

        logger.warning("Ollama | unexpected status=%s", resp.status_code)
        return {"fixed_code": "", "explanation": f"Ollama API error {resp.status_code}: {resp.text[:200]}"}

    except Exception as e:
        logger.error(f"OLLAMA ERROR | {str(e)}")
        return {
            "fixed_code": "",
            "explanation": f"Failed to reach Ollama server or timed out: {str(e)}"
        }

# ---------------- SESSION ----------------
app.permanent_session_lifetime = timedelta(minutes=30)

@app.before_request
def before_request():
    session.permanent = True
    if "user" in session:
        session.modified = True

# ---------------- CSRF ERROR HANDLER ----------------
from flask_wtf.csrf import CSRFError

@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    logger.warning(f"CSRF error: {e.description}")
    session.clear()
    return redirect("/login")

# ---------------- ENV ----------------
hostname = os.uname().nodename
git_sha = os.getenv("GIT_SHA", "unknown")

# ---------------- Auth service config ----------------
AUTH_SERVICE_URL = os.getenv("AUTH_SERVICE_URL", "http://localhost:8000/auth/google/")
AUTH_JWT_SECRET = os.getenv("AUTH_JWT_SECRET", "")

BASE_VENV_DIR = "/venvs"
os.makedirs(BASE_VENV_DIR, exist_ok=True)

# Pip packages that could be weaponized for host escape or network attacks
BLOCKED_PACKAGES = {
    "pwntools", "paramiko", "fabric", "scapy",
    "pyautogui", "pyperclip", "keyboard", "mouse",
}

# ---------------- Helpers ----------------
def safe_user(email):
    return re.sub(r'[^a-z0-9]', '_', email.split("@")[0].strip().lower())

def get_venv(email):
    username = safe_user(email)
    venv_path = f"{BASE_VENV_DIR}/{username}"
    python_bin = f"{venv_path}/bin/python"
    pip_bin = f"{venv_path}/bin/pip"

    if not os.path.exists(venv_path):
        logger.info("Venv | creating new venv | user=%s path=%s", username, venv_path)
        subprocess.run(["python3", "-m", "venv", venv_path], check=True)
        logger.info("Venv | created | user=%s", username)
    else:
        logger.info("Venv | reusing existing venv | user=%s", username)

    return venv_path, python_bin, pip_bin

# ---------------- Routes ----------------
@app.route("/login")
def login():
    logger.info("Route | GET /login | ip=%s", request.remote_addr)
    return render_template("login.html")

@app.route("/google-login")
def google_login():
    redirect_uri = os.getenv(
        "OAUTH_REDIRECT_URI",
        request.url_root.rstrip("/") + "/auth/callback"
    )
    logger.info("Route | GET /google-login | ip=%s redirect_uri=%s", request.remote_addr, redirect_uri)
    params = urllib.parse.urlencode({"redirect_after": redirect_uri})
    return redirect(f"{AUTH_SERVICE_URL}?{params}")

@app.route("/auth/callback")
def auth_callback():
    if not AUTH_JWT_SECRET:
        logger.error("Auth callback: AUTH_JWT_SECRET is not configured; rejecting login")
        return redirect("/login")

    token = request.args.get("access_token") or request.args.get("token")
    if not token:
        logger.error("Auth callback: no token in request args: %s", list(request.args.keys()))
        return redirect("/login")

    # Log that the token arrived via URL so operators know to harden the auth service
    logger.warning("Auth callback: token received as URL query param — consider switching to POST")

    try:
        payload = jwt.decode(token, AUTH_JWT_SECRET, algorithms=["HS256"])

        email = payload.get("email") or payload.get("sub")
        if not email:
            logger.error("Auth callback: no email in JWT payload")
            return redirect("/login")

        # Regenerate session to prevent session fixation
        session.clear()
        session["user"] = email
        logger.info("Auth callback: session created for %s", email)
        return redirect("/")

    except jwt.ExpiredSignatureError:
        logger.error("Auth callback: JWT expired")
        return redirect("/login")
    except jwt.InvalidTokenError as e:
        logger.error(f"Auth callback: invalid JWT: {str(e)}")
        return redirect("/login")
    except Exception as e:
        logger.error(f"Auth callback error: {str(e)}")
        return redirect("/login")

@app.route("/logout")
def logout():
    user = session.get("user", "anonymous")
    session.clear()
    logger.info("Route | GET /logout | user=%s", user)
    return redirect("/login")

@app.route("/", methods=["GET", "POST"])
def index():
    if "user" not in session:
        return redirect("/login")

    email = session["user"]
    venv_path, python_bin, pip_bin = get_venv(email)

    output = ""
    code = ""

    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("code", "")
        logger.info("Route | POST / | user=%s action=%s code_len=%d", email, action, len(code))

        # Enforce code length limit
        if len(code) > MAX_CODE_LENGTH:
            logger.warning("Code | exceeds limit | user=%s code_len=%d limit=%d", email, len(code), MAX_CODE_LENGTH)
            output = f"Error: Code exceeds {MAX_CODE_LENGTH} character limit ({len(code)} chars)."
            return render_template(
                "index.html",
                user=email, output=output, code=code,
                python_version=platform.python_version(),
                hostname=hostname, git_sha=git_sha
            )

        if action == "run":
            file = f"{venv_path}/code.py"
            logger.info("Exec | start | user=%s file=%s", email, file)
            with open(file, "w") as f:
                f.write(code)

            try:
                result = subprocess.run(
                    [python_bin, file],
                    capture_output=True,
                    text=True,
                    timeout=EXECUTION_TIMEOUT
                )
                output = result.stdout + result.stderr
                logger.info("Exec | done | user=%s returncode=%d stdout_len=%d stderr_len=%d",
                            email, result.returncode, len(result.stdout), len(result.stderr))

                # 🔥 AI INTEGRATION
                if result.returncode != 0:
                    logger.info("AI fix | triggered | user=%s returncode=%d", email, result.returncode)
                    ai_result = call_ollama_fix(code, output)

                    if ai_result:
                        output += "\n\n--- AI FIX ---\n"
                        output += ai_result.get("fixed_code", "")

                        output += "\n\n--- EXPLANATION ---\n"
                        output += ai_result.get("explanation", "")
                        logger.info("AI fix | appended to output | user=%s", email)

            except subprocess.TimeoutExpired:
                output = f"Error: Code execution timed out after {EXECUTION_TIMEOUT} seconds."
                logger.warning("TIMEOUT | user=%s timeout=%ds", email, EXECUTION_TIMEOUT)

        elif action == "list":
            logger.info("Packages | list | user=%s", email)
            result = subprocess.run(
                [pip_bin, "list", "--format=columns"],
                capture_output=True,
                text=True
            )
            output = result.stdout + result.stderr

    return render_template(
        "index.html",
        user=email,
        output=output,
        code=code,
        python_version=platform.python_version(),
        hostname=hostname,
        git_sha=git_sha
    )

# ---------------- Package Management ----------------
@app.route("/install", methods=["POST"])
def install():
    if "user" not in session:
        return "Unauthorized", 401

    email = session["user"]
    venv_path, python_bin, pip_bin = get_venv(email)
    modules = request.form.get("modules", "").strip()

    if not modules:
        return "No package specified"

    # Safety check
    for pkg in modules.split():
        clean_pkg = re.sub(r'[^a-zA-Z0-9_\-]', '', pkg).lower()
        if clean_pkg in BLOCKED_PACKAGES:
            logger.warning("Install | blocked package | user=%s pkg=%s", email, pkg)
            return f"Package '{pkg}' is blocked for security reasons"

    logger.info("Install | start | user=%s packages=%s", email, modules)
    result = subprocess.run(
        [pip_bin, "install"] + modules.split(),
        capture_output=True,
        text=True,
        timeout=60
    )
    logger.info("Install | done | user=%s returncode=%d", email, result.returncode)

    return result.stdout + result.stderr

@app.route("/uninstall", methods=["POST"])
def uninstall():
    if "user" not in session:
        return "Unauthorized", 401

    email = session["user"]
    venv_path, python_bin, pip_bin = get_venv(email)
    modules = request.form.get("modules", "").strip()

    if not modules:
        return "No package specified"

    logger.info("Uninstall | start | user=%s packages=%s", email, modules)
    result = subprocess.run(
        [pip_bin, "uninstall", "-y"] + modules.split(),
        capture_output=True,
        text=True,
        timeout=60
    )
    logger.info("Uninstall | done | user=%s returncode=%d", email, result.returncode)

    return result.stdout + result.stderr

@app.route("/packages")
def packages():
    if "user" not in session:
        return "Unauthorized", 401

    email = session["user"]
    venv_path, python_bin, pip_bin = get_venv(email)

    result = subprocess.run(
        [pip_bin, "list", "--format=columns"],
        capture_output=True,
        text=True
    )

    return result.stdout + result.stderr

# Exempt search from CSRF since it's a GET endpoint used by JS
@csrf.exempt
@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify([])

    try:
        resp = requests.get(
            f"https://pypi.org/pypi/{q}/json",
            timeout=5
        )

        if resp.status_code == 200:
            data = resp.json()
            info = data.get("info", {})
            return jsonify([{
                "name": info.get("name", q),
                "version": info.get("version", ""),
                "summary": info.get("summary", "")
            }])

        # Fallback: search via simple API
        resp2 = requests.get(
            f"https://pypi.org/simple/",
            headers={"Accept": "application/vnd.pypi.simple.v1+json"},
            timeout=5
        )

        if resp2.status_code == 200:
            projects = resp2.json().get("projects", [])
            matches = [p for p in projects if q.lower() in p.get("name", "").lower()][:10]
            return jsonify([{"name": m.get("name", ""), "version": "", "summary": ""} for m in matches])

    except Exception as e:
        logger.error(f"SEARCH ERROR | {str(e)}")

    return jsonify([{"name": q, "version": "", "summary": "Search unavailable"}])

@app.route("/health")
def health():
    status = {"app": "ok"}
    try:
        ollama_base = OLLAMA_URL.rsplit("/api", 1)[0]
        r = requests.get(ollama_base, timeout=2)
        status["ollama"] = "ok" if r.status_code == 200 else "degraded"
    except Exception:
        status["ollama"] = "unreachable"

    logger.info("Health | app=%s ollama=%s", status["app"], status["ollama"])
    http_code = 200 if status.get("ollama") != "unreachable" else 200
    return jsonify(status), http_code

# AI manual endpoint
@app.route("/mcp-fix", methods=["POST"])
def mcp_fix():
    if "user" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    email = session["user"]
    data = request.get_json()
    code = data.get("code", "")
    logger.info("MCP fix | request | user=%s code_len=%d", email, len(code))

    if len(code) > MAX_CODE_LENGTH:
        logger.warning("MCP fix | exceeds limit | user=%s code_len=%d", email, len(code))
        return jsonify({"error": f"Code exceeds {MAX_CODE_LENGTH} character limit"}), 400

    result = call_ollama_fix(code, "")
    logger.info("MCP fix | done | user=%s has_fixed_code=%s", email, bool(result and result.get("fixed_code")))
    return jsonify(result or {})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)