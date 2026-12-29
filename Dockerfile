FROM python:3.12-slim
WORKDIR /app
COPY workspace/ /app/
RUN useradd --create-home solver && chown -R solver /app
USER solver
CMD ["python3", "-c", "import searchcap; print('searchcap module ready')"]
