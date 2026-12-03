# Container for the Hugging Face Docker Space.
# HF builds this image on its servers and runs it on port 7860.

FROM python:3.12-slim

# Spaces run containers as user ID 1000, so create that user and use its home folder.
RUN useradd --create-home --uid 1000 user
USER user
# FORWARDED_ALLOW_IPS: trust X-Forwarded-* headers from HF's proxy, which handles HTTPS in front of us.
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FORWARDED_ALLOW_IPS=*
WORKDIR /home/user/app

# Install dependencies first. Docker caches this layer, so later code-only
# changes rebuild in seconds instead of reinstalling everything.
COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

COPY --chown=user app ./app

EXPOSE 7860
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--proxy-headers"]
