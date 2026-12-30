# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10@sha256:31744e294887be53884d2f1dc4b933d652c6be0517f3334171ca3be2d945b065 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:8f7cb19807b5fbc3e999f06005386a377608edb211f71f4fee919f593d00ed16
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
