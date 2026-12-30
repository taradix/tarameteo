# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10@sha256:31744e294887be53884d2f1dc4b933d652c6be0517f3334171ca3be2d945b065 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:7418990dfaa1711443a0dade11d679e1e47a04e45fca1606d8560e5d4fec3c92
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
