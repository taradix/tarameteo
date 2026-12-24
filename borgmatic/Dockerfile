# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10 AS influx

FROM ghcr.io/borgmatic-collective/borgmatic:2.2.3@sha256:706e759901ffe740e374ebc5d5cc9fcb6629e63b56cc845ad88097c45e00ee1e
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
