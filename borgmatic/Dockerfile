# borgmatic has no InfluxDB hook, so its image gets the influx CLI, a static binary, for influx backup.
FROM golang:1.27-alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS influx
# renovate: datasource=github-releases depName=influxdata/influx-cli
ARG INFLUX_CLI_VERSION=v2.9.1
# renovate: datasource=go depName=golang.org/x/text
ARG X_TEXT_VERSION=v0.45.0
WORKDIR /src
RUN cp -r "$(go mod download -json github.com/influxdata/influx-cli/v2@$INFLUX_CLI_VERSION | sed -n 's/.*"Dir": "\(.*\)",/\1/p')/." . \
  && chmod -R u+w . \
  && go get golang.org/x/text@$X_TEXT_VERSION \
  && CGO_ENABLED=0 go build -o /go/bin/influx ./cmd/influx

FROM ghcr.io/taradix/borgmatic:main@sha256:84303acf7a5041f1d0ad1d7feca40dc493c7757e77a61ab8537bd427a8dbc046
COPY --from=influx /go/bin/influx /usr/local/bin/influx
