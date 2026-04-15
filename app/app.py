from flask import Flask, render_template, request
import subprocess
import os
import sys
import platform
import uuid
import shutil

app = Flask(__name__)

@app.route("/health")
def health():
    return "Service is running", 200


@app.route("/", methods=["GET", "POST"])
def index():
    output = ""
    code = ""
    install_modules = ""

    python_version = platform.python_version()
    executable_path = sys.executable
    hostname = os.uname().nodename
    git_sha = os.getenv("GIT_SHA", "unknown")

    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("code", "")
        install_modules = request.form.get("install_modules", "")

        # validation
        if len(code) > 5000:
            output = "Code too large"
            return render_template("index.html", **locals())

        blocked = ["os.system", "subprocess", "socket"]
        for b in blocked:
            if b in code:
                output = "Restricted operation detected"
                return render_template("index.html", **locals())

        # workspace
        workdir = f"/tmp/{uuid.uuid4().hex}"
        os.makedirs(workdir, exist_ok=True)

        venv_path = f"{workdir}/venv"
        python_bin = f"{venv_path}/bin/python"
        pip_bin = f"{venv_path}/bin/pip"

        try:
            # create venv
            subprocess.run(["python3", "-m", "venv", venv_path], check=True)

            # LIST PACKAGES
            if action == "list":
                result = subprocess.run(
                    [pip_bin, "list"],
                    capture_output=True,
                    text=True
                )
                output = result.stdout

            else:
                # install modules (same request)
                if install_modules.strip():
                    result = subprocess.run(
                        [pip_bin, "install"] + install_modules.split(),
                        capture_output=True,
                        text=True,
                        timeout=30
                    )
                    output += result.stdout + result.stderr

                # run code
                if action == "run":
                    code_file = f"{workdir}/code.py"
                    with open(code_file, "w") as f:
                        f.write(code)

                    result = subprocess.run(
                        [python_bin, code_file],
                        capture_output=True,
                        text=True,
                        timeout=10
                    )
                    output += result.stdout + result.stderr

        except subprocess.TimeoutExpired:
            output = "Execution timed out"

        except Exception as e:
            output = str(e)

        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    return render_template(
        "index.html",
        output=output,
        code=code,
        install_modules=install_modules,
        python_version=python_version,
        executable_path=executable_path,
        hostname=hostname,
        git_sha=git_sha
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)