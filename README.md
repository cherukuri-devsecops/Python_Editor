# Python Runner 🚀

A high-performance, secure, and AI-enhanced Python Web IDE. Write, execute, and debug Python code directly in your browser with real-time feedback and intelligent error correction.

![Python Runner Preview](https://img.shields.io/badge/Version-1.0.0-blue?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?style=for-the-badge&logo=flask&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-Enabled-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white)

---

## ✨ Features

- **Isolated Execution**: Every user gets a dedicated, sandboxed Python virtual environment.
- **AI Code Fixer**: Integrated with **Ollama (Qwen2.5-Coder)** to analyze tracebacks and provide instant fixes.
- **Package Management**: Search, install, and uninstall PyPI packages directly from the UI.
- **Premium UI**: Modern dark theme with JetBrains Mono typography, line numbers, and a responsive layout.
- **Secure Authentication**: Google OAuth 2.0 integration for enterprise-grade login.
- **Production Ready**: Fully containerized, Helm-ready, and CI/CD optimized.

---

## 🛠️ Tech Stack

- **Backend**: Python 3.12, Flask, Gunicorn, Authlib, Flask-WTF.
- **AI Engine**: Ollama (Running `qwen2.5-coder:0.5b`).
- **Frontend**: Vanilla HTML5, CSS3 (Glassmorphism), JavaScript (ES6+).
- **DevOps**: Docker, Podman Compose, Helm v3, GitHub Actions.
- **Kubernetes**: HPA (Autoscaling), NetworkPolicies, Persistent Volumes (NFS).

---

## 📂 Project Structure

```text
.
├── .github/workflows/      # CI/CD pipelines (Build & Deploy)
├── app/                    # Flask Application
│   ├── static/             # CSS, JS, and Images
│   ├── templates/          # HTML templates (Jinja2)
│   ├── app.py              # Main application logic
│   └── Dockerfile          # App container definition
├── helm-deploy/            # Kubernetes Helm Chart
│   ├── templates/          # K8s manifests (Deployment, SVC, HPA, etc.)
│   └── values.yaml         # Chart configuration
├── ollama/                 # Ollama Configuration
│   └── Dockerfile          # Custom Ollama image with baked-in model
├── docker-compose.yml      # Local development setup
└── requirements.txt        # Python dependencies
```

---

## 🔒 Security Measures

- **Non-Root Execution**: Containers run as non-privileged users (`appuser` UID 1000).
- **Hardened Sandbox**: Code execution is isolated within virtual environments.
- **Input Sanitization**: XSS protection via strict Jinja2 escaping and DOM sanitization.
- **CSRF Protection**: All state-changing requests require a valid CSRF token.
- **Network Isolation**: Kubernetes NetworkPolicies restrict traffic to necessary ports only.
- **Execution Limits**: Built-in timeouts and code length restrictions to prevent DoS attacks.

---

## 🚀 Getting Started

### Prerequisites
- [Podman](https://podman.io/) or [Docker](https://www.docker.com/)
- [Google OAuth Credentials](https://console.cloud.google.com/)

### Local Development
1. Clone the repository.
2. Create a `.env` file in the root:
   ```env
   GOOGLE_CLIENT_ID=your_id
   GOOGLE_CLIENT_SECRET=your_secret
   SECRET_KEY=your_random_string
   ```
3. Spin up the stack:
   ```bash
   podman compose up --build
   ```
4. Access the IDE at `http://localhost:5001`.

---

## ☸️ Kubernetes Deployment

Deploy using the provided Helm chart:

```bash
helm upgrade python-editor ./helm-deploy \
  --namespace python-editor \
  --create-namespace \
  --install \
  --set secrets.GOOGLE_CLIENT_ID=${GOOGLE_CLIENT_ID} \
  --set secrets.GOOGLE_CLIENT_SECRET=${GOOGLE_CLIENT_SECRET} \
  --set secrets.SECRET_KEY=${SECRET_KEY}
```

---

## 🤝 Contributing

1. Review the [SECURITY.md](SECURITY.md) for vulnerability reporting.
2. Ensure all new code adheres to the production-readiness standards.
3. Test changes locally using `podman compose`.

---

## 📜 License

&copy; 2006 Sri Ram Cherukuri. All rights reserved.
