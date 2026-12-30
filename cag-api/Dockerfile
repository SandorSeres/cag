FROM python:3.12-slim
WORKDIR /app
# tiktoken is required for accurate counting (shared-local tokenizer = o200k_base).
# The BPE file ships in the package, so startup works without network access.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi uvicorn httpx tiktoken tzdata markdown beautifulsoup4 python-docx reportlab
COPY app.py review.py output_export.py knowledge_bases.py knowledge_map.py relation_map.py semantic_denoise.py semantic_denoise_v1.py semantic_consensus.py benchmark.py benchmark-questions.json benchmark-relations.json .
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

