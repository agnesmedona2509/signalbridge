# Packaging file for SignalBridge (practice project, made-up data)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Run as a normal user, not as the all-powerful root user
RUN useradd --create-home appuser
WORKDIR /app
COPY --chown=appuser:appuser . .
USER appuser

# By default, run all the tests. Another command can be given when the container starts.
CMD ["python", "-m", "unittest", "-q"]