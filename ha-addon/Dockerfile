ARG BUILD_FROM
FROM $BUILD_FROM

RUN pip3 install --no-cache-dir aiohttp

COPY run.sh /run.sh
COPY fingerd.py /app/fingerd.py

RUN chmod +x /run.sh

CMD ["/run.sh"]
