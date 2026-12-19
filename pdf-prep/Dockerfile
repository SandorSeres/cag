FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils python3 \
 && rm -rf /var/lib/apt/lists/*
# Do not give the process privileges inside the container: run with the host UID
# so converted text and archives are owned by the host user.
RUN useradd --create-home --uid 1004 prepuser
COPY convert.sh /usr/local/bin/convert.sh
COPY convert_pdf.py /usr/local/bin/convert_pdf.py
RUN chmod +x /usr/local/bin/convert.sh
USER prepuser
ENTRYPOINT ["/usr/local/bin/convert.sh"]
