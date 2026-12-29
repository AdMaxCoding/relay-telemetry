FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM gcc:14-bookworm AS native
WORKDIR /native
COPY collector/ ./
RUN g++ -std=c++20 -pthread -O2 -static-libgcc -static-libstdc++ main.cpp -o collector \
 && g++ -std=c++20 -O2 test.cpp -o detector_tests && ./detector_tests

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 RELAY_DATA=/app/data RELAY_BIND=0.0.0.0
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt 'psycopg[binary]>=3.2,<4' \
 && useradd --create-home --user-group --uid 10001 relay \
 && mkdir -p data build && chown relay:relay data
COPY backend/ ./backend/
COPY scripts/traffic.py ./scripts/traffic.py
COPY edge/ ./edge/
COPY common.py run.py ./
COPY --from=web /web/dist ./frontend/dist/
COPY --from=web /web/THIRD_PARTY_NOTICES.txt ./frontend/
COPY --from=native /native/collector ./build/collector
USER relay
EXPOSE 8000
CMD ["python", "run.py"]
