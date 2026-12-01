FROM eclipse-mosquitto:2.0
# Links the ghcr package to the repository.
LABEL org.opencontainers.image.source=https://github.com/taradix/tarameteo

RUN apk add --no-cache envsubst

COPY docker-entrypoint.sh /
ENTRYPOINT ["/docker-entrypoint.sh"]

EXPOSE 8883

CMD ["/usr/sbin/mosquitto", "-c", "/mosquitto/config/mosquitto.conf"]
