# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:4f1d694428c3209776a17aa0d71c79cd7b27a807393422460c6b2791662a9761
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
