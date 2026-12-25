FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock && useradd --create-home desk
COPY main.py retrieval.py ./
USER desk
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8100"]
