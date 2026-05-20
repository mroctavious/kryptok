FROM debian:bookworm-slim AS build

WORKDIR /src
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake libcurl4-openssl-dev libssl-dev nlohmann-json3-dev ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY CMakeLists.txt .
COPY src ./src

RUN cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --parallel

FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends libcurl4 openssl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /src/build/kryptok-tokenizer /usr/local/bin/kryptok-tokenizer

CMD ["kryptok-tokenizer"]

