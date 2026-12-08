ARG UBUNTU_RELEASE=24.04
FROM ubuntu:${UBUNTU_RELEASE}

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        python3 python3-apt python3-pytest \
    && rm -rf /var/lib/apt/lists/* /etc/apt/sources.list /etc/apt/sources.list.d/* \
    && touch /etc/uptriage-test-image

ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /src
