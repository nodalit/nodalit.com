# Booking receiver: a second Dokploy app on the same repo (build path: book/).
# Domain in Dokploy: nodalit.com, path /api, container port 8080. Volume: /data. Env: ADMIN_PASS, TZ=Europe/Copenhagen.
FROM python:3-alpine
RUN apk add --no-cache tzdata
ENV TZ=Europe/Copenhagen
WORKDIR /app
COPY server.py slots.txt ./
RUN adduser -D app && mkdir /data && chown app /data
USER app
EXPOSE 8080
CMD ["python3", "-u", "server.py"]
