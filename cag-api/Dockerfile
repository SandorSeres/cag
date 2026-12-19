FROM python:3.12-slim
WORKDIR /app
# A tiktoken a pontos tokenmereshez kell (a shared-local tokenizer = o200k_base). A BPE
# fajlt a csomag tartalmazza, ezert network nelkul is mukodik indulaskor.
RUN pip install --no-cache-dir fastapi uvicorn httpx tiktoken
COPY app.py review.py .
COPY static/ ./static/
# A merge a knowledge-all volume-ba ir, igy a folyamat ne root legyen. A futo
# felhasznalo UID-jet a compose addigja (user:), az itt megadott 1004 csak fallback.
RUN useradd --create-home --uid 1004 caguser
# A Docker a named volume root konyvtarat a kepc meglevo konyvtarabol masolja ki
# elso letrehozkor. Ha ezt nem itten hozzuk letre a helyes jogokkal, a volume gyokere
# always 0755 root marad, es a nem-root merge nem tud belei rni.
RUN mkdir -p /knowledge-all && chown 1004:1004 /knowledge-all
RUN mkdir -m 700 /review && chown 1004:1004 /review
USER caguser
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
