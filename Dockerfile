FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir aiohttp

COPY ha-addon/fingerd.py .

EXPOSE 79

CMD ["python", "fingerd.py"]
