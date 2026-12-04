# Test runner image for the end-to-end tests (see docker-compose-e2e.yml).
# The backend image only provides the Python dependencies; the repository is mounted at /repo at run time.
# Rebuild with a newer base when tools/requirements.txt changes.
ARG BASE_IMAGE=littleorange666/orange_judge:1.13.4
FROM ${BASE_IMAGE}

RUN pip3 install --no-cache-dir pytest fakeredis

WORKDIR /repo
ENV PYTHONDONTWRITEBYTECODE=1
# runs the whole suite (testpaths = tests); pass e.g. tests/e2e to run only the end-to-end tests
ENTRYPOINT ["python3", "-m", "pytest", "-p", "no:cacheprovider"]
