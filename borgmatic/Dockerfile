# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:7fc76867dcfc50474c1f8780e010a7e453f0ce648ba7e697d9379ef6ad4c001d
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
