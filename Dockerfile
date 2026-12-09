FROM python:3.12-alpine

WORKDIR /app

COPY tools/requirements.txt /app/

# pip stays in the image: tests/e2e/Dockerfile installs pytest on top of it
RUN pip3 install --no-cache-dir -r requirements.txt

COPY testlib /app/testlib
COPY langs /app/langs
COPY main.py /app/
COPY templates /app/templates
COPY static /app/static
COPY modules /app/modules
COPY migrations /app/migrations

CMD ["python3", "main.py"]