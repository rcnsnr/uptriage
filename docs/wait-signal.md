# Wait signal

[Türkçe](./wait-signal-tr.md)

Waiting a few days before installing a new package version is a common way to avoid
fresh regressions. The wait signal shows how long a candidate has been available. It
informs only: it never blocks or changes a plan (ADR-026).

## Offline (default)

`uptriage scan --write-state` records the first date this host saw each candidate
version in `/var/lib/uptriage/first-seen.json`. Scans, `uptriage explain` and JSON
output then show `first_seen` and `first_seen_days`. No network is used.

## Online (opt-in)

```toml
[signals]
online = true      # default false
forum = false      # default false; also search NVIDIA developer forum topics
hosts = []         # empty = built-in list of Ubuntu and NVIDIA repository hosts
```

With `online = true`, uptriage sends an HTTPS `HEAD` request for the candidate's
package file to an allowlisted repository host and reads `Last-Modified` as the
publication date. With `forum = true` it also searches
`forums.developer.nvidia.com` for the package name and version and reports the topic
count. Only the package file path or the package name and version leave the host:
no host name, device identifier or installed-package list. Hosts outside the
allowlist, such as private mirrors, are never contacted. Requests time out after 10
seconds, are retried once and cached for 24 hours. A failed lookup adds nothing.
