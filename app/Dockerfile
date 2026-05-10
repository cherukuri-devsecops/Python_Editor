FROM python:3.12-slim

WORKDIR /app

# Create non-root user for security
RUN useradd -m -u 1000 appuser

# Create virtual environment
RUN python3 -m venv /opt/venv

# Make venv default python
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip setuptools && \
    pip install --no-cache-dir -r requirements.txt

# Copy app files
COPY app/ /app/

# Change ownership to non-root user
RUN mkdir -p /venvs && chown -R appuser:appuser /app /opt/venv /venvs && chmod -R 775 /venvs

ARG GIT_SHA
ENV GIT_SHA=$GIT_SHA

EXPOSE 5000

# Switch to non-root user
USER appuser

# Run with gunicorn (production)
CMD ["gunicorn", "-k", "gthread", "-w", "2", "--threads", "8", "--timeout", "120", "-b", "0.0.0.0:5000", "--worker-tmp-dir", "/tmp", "app:app"]