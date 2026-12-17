FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils \
 && rm -rf /var/lib/apt/lists/*
# A kepesseget ne a kontenerben kapja meg a folyamat: a host UID-jevel fusson, igy a
# letrejovo konvertalt szoveg es archivum a host felhasználaja sajatja lesz.
RUN useradd --create-home --uid 1004 prepuser
COPY convert.sh /usr/local/bin/convert.sh
RUN chmod +x /usr/local/bin/convert.sh
USER prepuser
ENTRYPOINT ["/usr/local/bin/convert.sh"]
