FROM python:3.12-slim

WORKDIR /app

# create virtual environment
RUN python3 -m venv /opt/venv

# make venv default python
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# copy single file
COPY app.py /app/

# copy entire directory
COPY templates/ /app/templates/

EXPOSE 5000

CMD ["python3", "app.py"]
