from flask import Flask, render_template, request
import subprocess
import tempfile
import os
import sys
import platform

app = Flask(__name__)

# HEALTH CHECK (for Kubernetes)
@app.route("/health")
def health():
    return "Service is running", 200

@app.route("/", methods=["GET", "POST"])
def index():
    output = ""
    code = ""
    install_modules = ""
    uninstall_modules = ""

    python_version = platform.python_version()
    executable_path = sys.executable
    hostname = os.uname().nodename
    git_sha = os.getenv("GIT_SHA", "unknown")

    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("code", "")
        install_modules = request.form.get("install_modules", "")
        uninstall_modules = request.form.get("uninstall_modules", "")

        # INSTALL
        if action == "install" and install_modules.strip():
            result = subprocess.run(
                [sys.executable, "-m", "pip", "install"] + install_modules.split(),
                capture_output=True,
                text=True
            )
            output = result.stdout + result.stderr

        # UNINSTALL
        elif action == "uninstall" and uninstall_modules.strip():
            result = subprocess.run(
                [sys.executable, "-m", "pip", "uninstall", "-y"] + uninstall_modules.split(),
                capture_output=True,
                text=True
            )
            output = result.stdout + result.stderr

        # LIST PACKAGES
        elif action == "list":
            result = subprocess.run(
                [sys.executable, "-m", "pip", "list"],
                capture_output=True,
                text=True
            )
            output = result.stdout

        # RUN CODE
        elif action == "run":
            with tempfile.NamedTemporaryFile(delete=False, suffix=".py", mode="w") as tmp:
                tmp.write(code)
                tmp_path = tmp.name

            try:
                result = subprocess.run(
                    [sys.executable, tmp_path],
                    capture_output=True,
                    text=True,
                    timeout=20
                )
                output = result.stdout + result.stderr
            except subprocess.TimeoutExpired:
                output = "Execution timed out."
            finally:
                os.remove(tmp_path)

    return render_template(
        "index.html",
        output=output,
        code=code,
        install_modules=install_modules,
        uninstall_modules=uninstall_modules,
        python_version=python_version,
        executable_path=executable_path,
        hostname=hostname,
        git_sha=git_sha
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)