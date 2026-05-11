from flask import Flask, render_template, request, redirect, session, jsonify
from flask_wtf.csrf import CSRFProtect
from authlib.integrations.flask_client import OAuth
from werkzeug.middleware.proxy_fix import ProxyFix
import subprocess
import os
import platform
import time
from datetime import timedelta
import logging
import requests
import json
import re

# ---------------- LOGGER ----------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")

# ---------------- SECURITY CONFIG ----------------
app.config.update(
    SESSION_COOKIE_SECURE=os.getenv("FLASK_ENV_HTTPS", "false").lower() == "true",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    WTF_CSRF_TIME_LIMIT=None,
    WTF_CSRF_SSL_STRICT=False,
)

# CSRF protection
csrf = CSRFProtect(app)

# ---------------- RUNTIME CONFIG ----------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:0.5b")
EXECUTION_TIMEOUT = int(os.getenv("EXECUTION_TIMEOUT", "30"))
MAX_CODE_LENGTH = int(os.getenv("MAX_CODE_LENGTH", "10000"))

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
    try:
        resp = requests.post(OLLAMA_URL, headers={"Content-Type": "application/json"}, json=payload, timeout=60)
        if resp.status_code == 200:
            data = resp.json()
            content = data.get("response", "")
            parsed = extract_json(content)
            return parsed or {"fixed_code": code, "explanation": content}
        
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

# ---------------- OAuth ----------------
oauth = OAuth(app)
oauth.register(
    name="google",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    access_token_url="https://oauth2.googleapis.com/token",
    authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
    api_base_url="https://www.googleapis.com/oauth2/v3/",
    client_kwargs={"scope": "email profile"}
)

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
        subprocess.run(["python3", "-m", "venv", venv_path], check=True)

    return venv_path, python_bin, pip_bin

# ---------------- Routes ----------------
@app.route("/login")
def login():
    return render_template("login.html")

@app.route("/google-login")
def google_login():
    return oauth.google.authorize_redirect(
        redirect_uri=os.getenv("OAUTH_REDIRECT_URI"),
        prompt="select_account"
    )

@app.route("/auth/callback")
def auth_callback():
    try:
        token = oauth.google.authorize_access_token()
        resp = oauth.google.get("userinfo")
        user_info = resp.json()
        email = user_info.get("email")

        if not email:
            logger.error("OAuth callback: no email in userinfo response")
            return redirect("/login")

        session["user"] = email
        return redirect("/")

    except Exception as e:
        logger.error(f"OAuth callback error: {str(e)}")
        return redirect("/login")

@app.route("/logout")
def logout():
    session.clear()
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

        # Enforce code length limit
        if len(code) > MAX_CODE_LENGTH:
            output = f"Error: Code exceeds {MAX_CODE_LENGTH} character limit ({len(code)} chars)."
            return render_template(
                "index.html",
                user=email, output=output, code=code,
                python_version=platform.python_version(),
                hostname=hostname, git_sha=git_sha
            )

        if action == "run":
            file = f"{venv_path}/code.py"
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

                # 🔥 AI INTEGRATION
                if result.returncode != 0:
                    ai_result = call_ollama_fix(code, output)

                    if ai_result:
                        output += "\n\n--- AI FIX ---\n"
                        output += ai_result.get("fixed_code", "")

                        output += "\n\n--- EXPLANATION ---\n"
                        output += ai_result.get("explanation", "")

            except subprocess.TimeoutExpired:
                output = f"Error: Code execution timed out after {EXECUTION_TIMEOUT} seconds."
                logger.warning(f"TIMEOUT | user={email}")

        elif action == "list":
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
            return f"Package '{pkg}' is blocked for security reasons"

    result = subprocess.run(
        [pip_bin, "install"] + modules.split(),
        capture_output=True,
        text=True,
        timeout=60
    )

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

    result = subprocess.run(
        [pip_bin, "uninstall", "-y"] + modules.split(),
        capture_output=True,
        text=True,
        timeout=60
    )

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

    http_code = 200 if status.get("ollama") != "unreachable" else 200
    return jsonify(status), http_code

# AI manual endpoint
@app.route("/mcp-fix", methods=["POST"])
def mcp_fix():
    if "user" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json()
    code = data.get("code", "")

    if len(code) > MAX_CODE_LENGTH:
        return jsonify({"error": f"Code exceeds {MAX_CODE_LENGTH} character limit"}), 400

    result = call_ollama_fix(code, "")
    return jsonify(result or {})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)