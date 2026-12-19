# Booking receiver: a second Dokploy app on the same repo (build path: book/).
# Domain in Dokploy: nodalit.com, path /api, container port 8080. Volume: /data.
FROM python:3-alpine
WORKDIR /app
COPY server.py .
RUN adduser -D app && mkdir /data && chown app /data
USER app
EXPOSE 8080
CMD ["python3", "-u", "server.py"]
