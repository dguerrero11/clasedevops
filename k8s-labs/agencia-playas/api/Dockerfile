# python:3.12-slim y no -alpine a propósito: las ruedas binarias de psycopg
# son manylinux, no musl. En Alpine pip intentaría compilar desde fuente y el
# build de Kaniko fallaría sin compilador. Buen ejemplo de por qué la imagen
# base no es un detalle estético.
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

ENV PORT=8080
EXPOSE 8080

# 2 workers: suficiente para la clase y deja ver el reparto entre pods.
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "--access-logfile", "-", "app:app"]
