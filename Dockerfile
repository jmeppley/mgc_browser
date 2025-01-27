FROM python:3.10

WORKDIR /app

COPY requirements.txt .

RUN pip install -q --progress-bar off --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["gunicorn", "-b", "0.0.0.0:8000", "-w", "5", "mgc_server.wsgi_docker", "--timeout", "0"]

