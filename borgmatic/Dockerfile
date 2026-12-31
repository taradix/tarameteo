# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10@sha256:31744e294887be53884d2f1dc4b933d652c6be0517f3334171ca3be2d945b065 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:0e6ebdc978ba28197ffa66ee1cb348e50d53103873e0a9231fa32c5df1b18b0c
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
