# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10 AS influx

FROM ghcr.io/borgmatic-collective/borgmatic:2.2.2@sha256:66da4e0545e884feb48aea663326be6b64eeebe76714449a633796d06904e95b
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
