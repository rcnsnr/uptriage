FROM ubuntu:24.04

# systemd as PID 1 inside a disposable container; the smoke test validates the
# packaged units under their real hardening (ProtectSystem=strict & friends).
# Units that assume real hardware or a booted system are masked to keep the
# container's boot quiet; they are irrelevant to the validation.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        systemd python3-apt \
    && rm -rf /var/lib/apt/lists/* \
    && systemctl mask -- \
        systemd-firstboot.service \
        systemd-networkd-wait-online.service \
        systemd-udev-trigger.service \
        systemd-udevd.service \
        systemd-modules-load.service \
        systemd-timedated.service \
        systemd-timesyncd.service \
        apt-daily.timer \
        apt-daily-upgrade.timer \
        e2scrub_all.timer \
        e2scrub_reap.service

STOPSIGNAL SIGRTMIN+3
CMD ["/usr/lib/systemd/systemd"]
