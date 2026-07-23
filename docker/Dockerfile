# One image for all three services; ECS overrides the command per service.
FROM python:3.12-slim

WORKDIR /app
COPY requirements-runtime.txt .
RUN pip install --no-cache-dir -r requirements-runtime.txt

COPY services/ services/

# Default; overridden by each ECS container definition.
CMD ["python", "-m", "services.poller.main"]
