FROM python:3.12-slim
RUN pip install --no-cache-dir --disable-pip-version-check pytest==9.2.0
ENV PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 HOME=/tmp
WORKDIR /project
USER 65534:65534
ENTRYPOINT ["python", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", "--color=no"]
