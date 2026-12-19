FROM python:3.12-slim
WORKDIR /app
# tiktoken is required for accurate counting (shared-local tokenizer = o200k_base).
# The BPE file ships in the package, so startup works without network access.
RUN pip install --no-cache-dir fastapi uvicorn httpx tiktoken tzdata
COPY app.py review.py .
COPY static/ ./static/
# merge writes to the knowledge-all volume, so the process must not be root.
# Compose sets the runtime user's UID (user:); 1004 here is only a fallback.
RUN useradd --create-home --uid 1004 caguser
# Docker copies the named volume root from the image directory on first creation.
# If we do not create it with the correct ownership here, the volume root stays
# 0755 root and the non-root merge cannot write into it.
RUN mkdir -p /knowledge-all && chown 1004:1004 /knowledge-all
RUN mkdir -m 700 /review && chown 1004:1004 /review
USER caguser
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
