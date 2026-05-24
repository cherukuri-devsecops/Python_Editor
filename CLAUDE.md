# CLAUDE.md — Python Runner (AI Assistant Reference)

## Project Overview

Python Runner is a browser-based Python IDE with per-user sandboxed execution environments and AI-powered error correction via a locally hosted Ollama LLM. It is deployed on Kubernetes via Helm and authenticated through Google OAuth 2.0.

**Live URL:** `https://python-editor.cloud-devsecops.com`
**DockerHub images:** `cherukuri1991/python-editor`, `cherukuri1991/ollama-coder`

---

## Repository Structure

```
.
├── app/
│   ├── app.py              # Flask application — all routes and business logic
│   ├── Dockerfile          # Production container (python:3.12-slim, non-root)
│   ├── __init__.py
│   ├── static/
│   │   ├── css/style.css   # Full dark-theme UI (glassmorphism)
│   │   └── images/favicon.svg
│   └── templates/
│       ├── index.html      # Main IDE (editor + output + package manager)
│       └── login.html      # Google OAuth login page
├── helm-deploy/
│   ├── Chart.yaml
│   ├── values.yaml         # Image tags, resource limits, NFS config
│   └── templates/          # K8s manifests: Deployment, Service, Ingress,
│                           # HPA, ConfigMap, Secret, PV, PVC, NetworkPolicy
├── ollama/
│   └── Dockerfile          # Bakes qwen2.5-coder:0.5b into the image at build time
├── .github/
│   └── workflows/
│       └── build_deploy.yml  # CI/CD: build → push → Helm deploy
├── docker-compose.yml      # Local dev stack (python-editor + ollama)
├── requirements.txt        # Flask, Gunicorn, Authlib, Flask-WTF, Requests
└── SECURITY.md
```

---

## Application Architecture

### Flask Backend (`app/app.py`)

Single-file Flask application with these functional sections:

- **Security config** — CSRF via Flask-WTF, secure/HttpOnly/SameSite cookies, ProxyFix for ingress
- **Session management** — 30-minute server-side sessions, renewed on each request
- **OAuth** — Authlib Google OAuth 2.0; stores `email` in session after callback
- **Per-user venvs** — Each user gets an isolated venv at `/venvs/<safe_username>/`
- **Code execution** — `subprocess.run` with the user's venv Python, 30s timeout
- **AI integration** — On non-zero exit code, calls local Ollama to suggest a fix
- **Package management** — pip install/uninstall/list within user's venv, with a blocklist

### AI Fix Flow

1. User code fails → `call_ollama_fix(code, error_output)` is called
2. POSTs to `OLLAMA_URL` (default `http://ollama:11434/api/generate`) with `qwen2.5-coder:0.5b`
3. Response parsed as JSON: `{"fixed_code": "...", "explanation": "..."}`
4. Output appended to the terminal panel in the UI

### Frontend (`app/templates/index.html`)

Vanilla JS (no framework). Key behaviors:
- Tab inserts 4 spaces; Ctrl+Enter submits code
- CSRF token read from `<meta name="csrf-token">` and sent as `X-CSRFToken` header on fetch calls
- `autoFix()` calls `POST /mcp-fix` — note: the JS currently POSTs to `/run` (a missing route); this is a known bug
- Package search debounced 300ms against `GET /search?q=` → PyPI API

---

## API Routes

| Method | Route | Auth | CSRF | Description |
|--------|-------|------|------|-------------|
| GET | `/login` | No | No | Login page |
| GET | `/google-login` | No | No | Redirect to Google OAuth |
| GET | `/auth/callback` | No | No | OAuth callback, sets session |
| GET | `/logout` | No | No | Clears session |
| GET/POST | `/` | Yes | Yes | Main IDE; POST runs code or lists packages |
| POST | `/install` | Yes | Yes | pip install in user venv |
| POST | `/uninstall` | Yes | Yes | pip uninstall in user venv |
| GET | `/packages` | Yes | No | pip list for user venv |
| GET | `/search` | Yes | Exempt | PyPI package search |
| GET | `/health` | No | No | Health check (also pings Ollama) |
| POST | `/mcp-fix` | Yes | Yes | Manual AI fix trigger |

---

## Environment Variables

### Required (secrets)

| Variable | Description |
|----------|-------------|
| `GOOGLE_CLIENT_ID` | Google OAuth app client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth app client secret |
| `SECRET_KEY` | Flask session signing key (random string) |

### Optional (runtime config)

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_URL` | `http://ollama:11434/api/generate` | Ollama API endpoint |
| `OLLAMA_MODEL` | `qwen2.5-coder:0.5b` | Model name |
| `EXECUTION_TIMEOUT` | `30` | Code execution timeout in seconds |
| `MAX_CODE_LENGTH` | `10000` | Max characters allowed per submission |
| `OAUTH_REDIRECT_URI` | — | Full callback URL for Google OAuth |
| `FLASK_ENV_HTTPS` | `false` | Set `true` to enable `SESSION_COOKIE_SECURE` |
| `GIT_SHA` | `unknown` | Injected at build time, displayed in UI |

---

## Local Development

### Prerequisites
- Docker or Podman with compose support
- Google OAuth credentials with `http://localhost:5001/auth/callback` as an authorized redirect URI

### Setup

```bash
# 1. Create .env in project root
cat > .env <<EOF
GOOGLE_CLIENT_ID=your_client_id
GOOGLE_CLIENT_SECRET=your_client_secret
SECRET_KEY=any_random_string
EOF

# 2. Start the full stack (app + ollama)
podman compose up --build
# or
docker compose up --build

# 3. Open http://localhost:5001
```

The Ollama image bakes the model in at build time — first build is slow (~1-2 GB download). Subsequent builds use the cached layer unless `ollama/Dockerfile` changes.

Local compose runs the app container as root (UID 0) due to macOS/Podman UID remapping; production Kubernetes uses `appuser` (UID 1000).

### Running Only the App (no AI)

Set `OLLAMA_URL` to a non-existent address — the app degrades gracefully; AI fix simply returns an error message instead of crashing.

---

## CI/CD Pipeline (`.github/workflows/build_deploy.yml`)

Triggers on push to `main`. Three jobs run in sequence:

1. **build-app** — Builds `app/Dockerfile` with `GIT_SHA` build-arg, pushes `cherukuri1991/python-editor:<7-char-sha>`
2. **build-ollama** — Builds `ollama/Dockerfile` (bakes model), pushes both `:<7-char-sha>` and `:latest`
3. **deploy** — Runs `helm upgrade --install` against the production cluster, then verifies rollout and hits `/health`

Runners: self-hosted ARC runner set (`arc-runner-set`). Required GitHub secrets: `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SECRET_KEY`, `KUBE_CONFIG`.

**To trigger a deploy:** merge to `main`. The image tag is the 7-character git SHA automatically.

---

## Kubernetes / Helm Deployment

```bash
# Deploy or upgrade
helm upgrade python-editor ./helm-deploy \
  --namespace python-editor \
  --create-namespace \
  --install \
  --set image.tag=<7-char-sha> \
  --set secrets.GOOGLE_CLIENT_ID=<id> \
  --set secrets.GOOGLE_CLIENT_SECRET=<secret> \
  --set secrets.SECRET_KEY=<key>
```

### Key Helm Values (`helm-deploy/values.yaml`)

- `image.tag` — must be updated manually for out-of-CI deploys; CI sets it automatically
- `replicaCount: 2` with HPA scaling 2–10 replicas on CPU
- `persistence` — NFS-backed PVC at `10.0.0.40:/data/nfs/python_editor` (10Gi) for `/venvs`
- Ingress: nginx class, host `python-editor.cloud-devsecops.com`
- App resources: 200m/256Mi request, 1 CPU/1Gi limit
- Ollama resources: 500m/512Mi request, 2 CPU/2Gi limit

### Deployed Resources

- `Deployment/python-editor` — Flask app (gunicorn, gthread, 2 workers × 8 threads)
- `Deployment/ollama` — Ollama LLM server
- `Service/python-editor`, `Service/ollama-service` — ClusterIP
- `Ingress/python-editor` — nginx ingress
- `HPA/python-editor` — autoscaler
- `PersistentVolume` + `PersistentVolumeClaim` — NFS for venvs
- `ConfigMap/python-editor` — env vars
- `Secret/python-editor-secret` — OAuth credentials + secret key
- `NetworkPolicy/python-editor` — restricts ingress/egress

---

## Security Model

### Code Execution Sandbox

- Each authenticated user gets `/venvs/<safe_username>/` — a Python venv named from the local part of their email with non-alphanumeric chars replaced by `_`
- Code runs as the venv's Python binary via `subprocess.run`, not `shell=True`
- Hard timeout: 30 seconds (configurable)
- Hard code length: 10,000 characters (configurable)

### Blocked pip Packages

Packages that could enable host escape or network attacks are blocked:
`pwntools`, `paramiko`, `fabric`, `scapy`, `pyautogui`, `pyperclip`, `keyboard`, `mouse`

The blocklist is in `app.py:126-129`. Add new entries to `BLOCKED_PACKAGES`.

### Auth & Session

- All routes except `/login`, `/google-login`, `/auth/callback`, `/logout`, `/health` require a valid session
- Sessions expire after 30 minutes of inactivity (server-side) and 30 minutes client-side (JS timer redirects to `/logout`)
- CSRF: Flask-WTF protects all POST routes; `/search` is exempt (GET-only, read-only)
- CSRF token delivered via `<meta name="csrf-token">` and sent as `X-CSRFToken` header in fetch calls

---

## Development Conventions

### Python (Flask backend)

- All business logic lives in `app/app.py` — no separate modules currently
- Flask routes check `if "user" not in session` and return 401 or redirect immediately
- Subprocess calls always use list form (`[bin, arg1, arg2]`), never `shell=True`
- Logging via `logging.getLogger(__name__)` at INFO level; use `logger.warning/error` for anomalies
- `safe_user(email)` sanitizes email → filesystem-safe string; always use it before constructing `/venvs/` paths

### Frontend (Vanilla JS)

- CSRF token must be sent on every mutating fetch: read from `document.querySelector('meta[name="csrf-token"]').getAttribute('content')`
- No build step; JS is inline in `index.html`
- Toast notifications via `showToast(message, type)` — types: `info`, `success`, `warn`, `error`
- Status bar updated via `setStatus(text, className)` — classes: `status-ready`, `status-running`, `status-error`

### Helm / Kubernetes

- When changing the app image, update `image.tag` in `values.yaml` — the `rollout-trigger` annotation forces pod restarts even if the tag is the same
- Do not add a volume mount to the ollama deployment — it would shadow `/home/ollamauser/.ollama` and hide the baked-in model
- NFS PV is pre-provisioned with a `pre-upgrade` hook to handle immutable field changes

### Dependency Management

- Python deps pinned in `requirements.txt`; Dependabot opens PRs for updates automatically (see `.github/dependabot.yml`)
- No `pip install` in local development outside of Docker — always build the container

---

## Known Issues / Gotchas

- The `autoFix()` JS function in `index.html:320` POSTs to `/run` which does not exist as a route; it should POST to `/mcp-fix`. This means the "AI Fix" button on the toolbar does not work end-to-end via AJAX.
- The Ollama Dockerfile uses `sleep 3` for startup during model pull — this is intentional and not a race condition; a retry loop follows.
- `docker-compose.yml` runs the app as root (`user: "0:0"`) for local dev only; the production Dockerfile uses `USER appuser`.
- `SESSION_COOKIE_SECURE` is controlled by `FLASK_ENV_HTTPS`; this must be `true` in production (set in Helm `values.yaml`).
