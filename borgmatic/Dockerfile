# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:826a405f4b58f95d703165b07af718585eb4c3ea8b06865e6e72518eec89f130
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
