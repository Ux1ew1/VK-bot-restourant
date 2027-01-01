FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /srv/requests && chown 10001 /srv/requests
USER 10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0"]
