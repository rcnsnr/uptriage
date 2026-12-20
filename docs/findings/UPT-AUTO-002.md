# UPT-AUTO-002: needrestart may restart services automatically

[Türkçe](./UPT-AUTO-002-tr.md)

Default severity: **INFO**

## What

needrestart is installed and not configured for list mode (`$nrconf{restart} = 'l'`).

## Why it matters

After package updates in a non-interactive session, needrestart can restart services automatically.

## Evidence example

```text
restart mode not configured (automatic when not interactive)
```

## What to do

uptriage sets `NEEDRESTART_SUSPEND=1` for its own transactions. Set list mode if other tools should not restart services.

## False positives

The finding reads only `needrestart.conf` and `conf.d/*.conf`.
