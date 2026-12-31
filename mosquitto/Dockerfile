FROM eclipse-mosquitto:2.0@sha256:6a332cc7a8dbe011cbc076180cbb76b37c6f0f55809682ea08e7980ef0112ad9
# Links the ghcr package to the repository.
LABEL org.opencontainers.image.source=https://github.com/taradix/tarameteo

RUN apk upgrade --no-cache && apk add --no-cache envsubst

COPY docker-entrypoint.sh /
ENTRYPOINT ["/docker-entrypoint.sh"]

EXPOSE 8883

CMD ["/usr/sbin/mosquitto", "-c", "/mosquitto/config/mosquitto.conf"]
