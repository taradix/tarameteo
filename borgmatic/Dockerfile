# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM influxdb:2.10 AS influx

FROM ghcr.io/taradix/borgmatic:main@sha256:667429aa8f9ecafaf8aedf3fa521e12d96e5b5519d17d212de639e80d46e315f
COPY --from=influx /usr/local/bin/influx /usr/local/bin/influx
