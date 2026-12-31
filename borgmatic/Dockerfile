# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10@sha256:31744e294887be53884d2f1dc4b933d652c6be0517f3334171ca3be2d945b065 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:dbaf5d16461da615df2ef1a3850e984b0ac9a573816cdd750819c6fb6981f106
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
