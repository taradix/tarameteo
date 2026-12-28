# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:d9876ec9223d9d7052aeb239bebba8540013ca06ebe4dc7ef0fa1986691f095e
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
