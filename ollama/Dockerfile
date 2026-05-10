FROM ollama/ollama:latest

# ── 1. Pull the model as root ───────────────────────────────────────
#    Use a non-default port (11435) for the build-time server to avoid
#    conflicts with any pre-existing ollama process in the base image.
ENV OLLAMA_MODELS=/root/.ollama/models

RUN OLLAMA_HOST=127.0.0.1:11435 ollama serve & \
    OLLAMA_PID=$! && \
    echo "Waiting for Ollama to start on build port 11435..." && \
    sleep 3 && \
    for i in $(seq 1 30); do \
      OLLAMA_HOST=127.0.0.1:11435 ollama list >/dev/null 2>&1 && break; \
      echo "  retrying ($i)..."; sleep 1; \
    done && \
    echo "Pulling qwen2.5-coder:0.5b..." && \
    OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen2.5-coder:0.5b && \
    echo "Model pull complete. Stopping build server..." && \
    kill $OLLAMA_PID 2>/dev/null; \
    wait $OLLAMA_PID 2>/dev/null; true

# Verify model files exist
RUN ls -la /root/.ollama/models/ && echo "✅ Models verified"

# ── 2. Create non-root user and relocate everything ────────────────
RUN useradd -m -u 1001 ollamauser && \
    mkdir -p /home/ollamauser/.ollama && \
    cp -a /root/.ollama/. /home/ollamauser/.ollama/ && \
    chown -R ollamauser:ollamauser /home/ollamauser/.ollama && \
    rm -rf /root/.ollama

# ── 3. Runtime config ──────────────────────────────────────────────
ENV OLLAMA_MODELS=/home/ollamauser/.ollama/models
ENV OLLAMA_HOST=0.0.0.0:11434

USER ollamauser

EXPOSE 11434

# Inherited from base: ENTRYPOINT ["/bin/ollama"] CMD ["serve"]
