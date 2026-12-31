# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10@sha256:31744e294887be53884d2f1dc4b933d652c6be0517f3334171ca3be2d945b065 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:54090ae64c5089357ed0ee4c20ea018092a3fa58138095b177059b9edf471c7a
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
