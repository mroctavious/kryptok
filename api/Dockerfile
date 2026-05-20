FROM python:3.12-alpine

WORKDIR /app

RUN apk add --no-cache build-base libffi-dev openssl-dev python3-dev linux-headers ca-certificates

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY kryptok_api ./kryptok_api

EXPOSE 8080
CMD ["uvicorn", "kryptok_api.main:app", "--host", "0.0.0.0", "--port", "8080"]

