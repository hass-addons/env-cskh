FROM python:3.12-alpine

WORKDIR /app
COPY run.sh main.py client.py /
RUN chmod +x /run.sh && adduser -D app
USER app

CMD ["/run.sh"]
