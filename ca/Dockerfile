FROM alpine:3.24
# Links the ghcr package to the repository.
LABEL org.opencontainers.image.source=https://github.com/taradix/tarameteo

RUN apk add --no-cache openssl

COPY init.sh publish.sh /
