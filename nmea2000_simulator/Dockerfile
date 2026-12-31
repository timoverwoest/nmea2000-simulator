# https://contributors.home-assistant.io/apps/reference/configuration/#app-dockerfile
# Home Assistant builds this image on the device itself.
FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt /tmp/
RUN pip install --no-cache-dir --only-binary :all: -r /tmp/requirements.txt

COPY main.py /app/
COPY n2ksim /app/n2ksim

CMD ["python3", "/app/main.py"]
