# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10@sha256:31744e294887be53884d2f1dc4b933d652c6be0517f3334171ca3be2d945b065 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:3f1dc389d746d518a2b665ba9ecace2c1d12d56e628d0f995a45f4976ead4378
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
