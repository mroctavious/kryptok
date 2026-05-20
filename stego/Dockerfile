FROM python:3.12-alpine

WORKDIR /app

RUN apk add --no-cache build-base python3-dev jpeg-dev zlib-dev ca-certificates

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY kryptok_stego ./kryptok_stego

CMD ["python", "-m", "kryptok_stego.worker"]

