from flask import Flask, render_template, request, redirect, session, jsonify, make_response
from authlib.integrations.flask_client import OAuth
import subprocess
import os
import platform
import time
from datetime import timedelta
import logging

# ---------------- LOGGER ----------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")

# ---------------- SESSION TIMEOUT ----------------
app.permanent_session_lifetime = timedelta(minutes=2)

@app.before_request
def before_request():
    session.permanent = True

    # refresh session
    if "user" in session:
        session.modified = True

    # log request
    logger.info(f"REQUEST | {request.method} {request.path} | user={session.get('user')}")

# ---------------- ENV ----------------
hostname = os.uname().nodename
git_sha = os.getenv("GIT_SHA", "unknown")

# ---------------- Google OAuth ----------------
oauth = OAuth(app)
oauth.register(
    name="google",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"}
)

BASE_VENV_DIR = "/venvs"
os.makedirs(BASE_VENV_DIR, exist_ok=True)

# ---------------- Security ----------------
BLOCKED_PACKAGES = {"os", "sys", "subprocess"}
MAX_INSTALLS_PER_MINUTE = 10
user_usage = {}

# ---------------- Helpers ----------------
def safe_user(email):
    return email.split("@")[0].strip().lower()

def get_venv(email):
    username = safe_user(email)
    venv_path = f"{BASE_VENV_DIR}/{username}"
    python_bin = f"{venv_path}/bin/python"
    pip_bin = f"{venv_path}/bin/pip"

    if not os.path.exists(venv_path):
        logger.info(f"Creating venv for user={email}")
        subprocess.run(["python3", "-m", "venv", venv_path], check=True)

    return venv_path, python_bin, pip_bin

def validate_modules(modules):
    for m in modules.split():
        if m in BLOCKED_PACKAGES:
            logger.warning(f"Blocked package attempt: {m}")
            return False, f"Blocked: {m}"
    return True, ""

def check_rate_limit(user):
    now = time.time()
    history = user_usage.get(user, [])
    history = [t for t in history if now - t < 60]

    if len(history) >= MAX_INSTALLS_PER_MINUTE:
        logger.warning(f"Rate limit exceeded for user={user}")
        return False

    history.append(now)
    user_usage[user] = history
    return True

# ---------------- Auth ----------------
# @app.route("/login")
# def login():
#     redirect_uri = os.getenv(
#         "OAUTH_REDIRECT_URI",
#         "http://localhost:5001/auth/callback"
#     )

#     logger.info(f"LOGIN INIT | redirect_uri={redirect_uri}")

#     return oauth.google.authorize_redirect(
#         redirect_uri=redirect_uri
#     )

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
        user_info = token.get("userinfo")

        session["user"] = user_info["email"]

        logger.info(f"LOGIN SUCCESS | user={session['user']}")

        return redirect("/")

    except Exception as e:
        logger.error(f"LOGIN ERROR | {str(e)}")
        return "Authentication failed", 500

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

# ---------------- Install ----------------
@app.route("/install", methods=["POST"])
def install_api():
    if "user" not in session:
        logger.warning("INSTALL | Unauthorized")
        return "Unauthorized", 401

    email = session["user"]
    _, _, pip_bin = get_venv(email)

    modules = request.form.get("modules", "")
    logger.info(f"INSTALL | user={email} | modules={modules}")

    ok, msg = validate_modules(modules)
    if not ok:
        return msg

    if not check_rate_limit(email):
        return "Rate limit exceeded"

    result = subprocess.run(
        [pip_bin, "install"] + modules.split(),
        capture_output=True,
        text=True
    )

    return result.stdout + result.stderr

# ---------------- Uninstall ----------------
@app.route("/uninstall", methods=["POST"])
def uninstall_api():
    if "user" not in session:
        logger.warning("UNINSTALL | Unauthorized")
        return "Unauthorized", 401

    email = session["user"]
    _, _, pip_bin = get_venv(email)

    modules = request.form.get("modules", "")
    logger.info(f"UNINSTALL | user={email} | modules={modules}")

    result = subprocess.run(
        [pip_bin, "uninstall", "-y"] + modules.split(),
        capture_output=True,
        text=True
    )

    return result.stdout + result.stderr

# ---------------- Packages ----------------
@app.route("/packages")
def packages():
    if "user" not in session:
        logger.warning("PACKAGES | Unauthorized")
        return "Unauthorized", 401

    email = session["user"]
    _, _, pip_bin = get_venv(email)

    logger.info(f"LIST PACKAGES | user={email}")

    result = subprocess.run(
        [pip_bin, "list"],
        capture_output=True,
        text=True
    )
    return result.stdout

# ---------------- SEARCH ----------------
@app.route("/search")
def search():
    query = request.args.get("q", "").strip()

    if not query:
        return jsonify([])

    try:
        import requests

        logger.info(f"SEARCH | query={query}")

        resp = requests.get(f"https://pypi.org/pypi/{query}/json", timeout=3)

        if resp.status_code == 200:
            data = resp.json()
            info = data.get("info", {})

            return jsonify([{
                "name": info.get("name"),
                "version": info.get("version"),
                "summary": info.get("summary"),
                "home_page": info.get("home_page"),
                "install": f"pip install {query}",
                "usage": f"import {query}"
            }])

        return jsonify([])

    except Exception as e:
        logger.error(f"SEARCH ERROR | query={query} | error={str(e)}")
        return jsonify([])

# ---------------- Main ----------------
@app.route("/", methods=["GET", "POST"])
def index():
    if "user" not in session:
        logger.info("INDEX | redirect to login")
        return redirect("/login")

    email = session["user"]
    venv_path, python_bin, pip_bin = get_venv(email)

    output = ""
    code = ""

    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("code", "")

        if action == "run":
            logger.info(f"RUN CODE | user={email}")

            file = f"{venv_path}/code.py"
            with open(file, "w") as f:
                f.write(code)

            result = subprocess.run(
                [python_bin, file],
                capture_output=True,
                text=True
            )
            output = result.stdout + result.stderr

        elif action == "list":
            logger.info(f"LIST ACTION | user={email}")

            result = subprocess.run(
                [pip_bin, "list"],
                capture_output=True,
                text=True
            )
            output = result.stdout

    return render_template(
        "index.html",
        user=email,
        output=output,
        code=code,
        python_version=platform.python_version(),
        hostname=hostname,
        git_sha=git_sha
    )

# ---------------- Health ----------------
@app.route("/health")
def health():
    logger.info("HEALTH CHECK")
    return "OK"

# ---------------- Load Test ----------------
@app.route("/load-test")
def load_test():
    import time
    time.sleep(0.1)
    return "OK"

if __name__ == "__main__":
    logger.info("Starting Flask app...")
    app.run(host="0.0.0.0", port=5000)