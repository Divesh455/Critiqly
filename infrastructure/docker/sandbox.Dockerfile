# Image used to run tests. Add your repository's test dependencies here:
# the sandbox has no network at run time.
FROM python:3.12-slim
RUN pip install --no-cache-dir pytest==9.2.0 ruff==0.17.8 mypy==1.15.0
USER 10001:10001
WORKDIR /workspace
