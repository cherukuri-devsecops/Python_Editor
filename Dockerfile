FROM python:3.12-slim

WORKDIR /app

# create virtual environment
RUN python3 -m venv /opt/venv

# make venv default python
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# copy app files
COPY app/ /app/

ARG GIT_SHA

ENV GIT_SHA=$GIT_SHA

EXPOSE 5000

# run with gunicorn (production)
CMD ["gunicorn", "-w", "4", "-b", "0.0.0.0:5000", "app:app"]