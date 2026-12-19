FROM python:3.12-alpine

WORKDIR /app
COPY run.sh main.py client.py billing.py /
RUN chmod +x /run.sh

CMD ["/run.sh"]
