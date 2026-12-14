FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENV=production \
    PORT=3001

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY defense_starter/ ./defense_starter/
COPY tejo_desk/ ./tejo_desk/
COPY packs/tejo/ ./packs/tejo/

EXPOSE 3001

CMD ["sh", "-c", "uvicorn tejo_desk.server:app --host 0.0.0.0 --port ${PORT:-3001}"]
