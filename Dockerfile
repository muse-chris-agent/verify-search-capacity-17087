FROM python:3.12.7-slim-bookworm@sha256:60d9996b6a8a3689d36db740b49f4327be3be09a21122bd02fb8895abb38b50d
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.lock ./requirements.lock
RUN pip install --no-cache-dir -r requirements.lock
COPY workspace/ /app/
COPY db/init/ ./db/init/
COPY fixtures/ ./fixtures/
COPY instruction.md ./instruction.md
RUN useradd --create-home solver && chown -R solver /app
USER solver
CMD ["python3", "-B", "searchcap.py", "stack-check"]
