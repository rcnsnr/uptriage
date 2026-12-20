# UPT-REPO-004: Globally trusted APT keys without an owning package

[Türkçe](./UPT-REPO-004-tr.md)

Default severity: **WARNING**

## What

Keys in `/etc/apt/trusted.gpg.d/` have no owning package, or the legacy `/etc/apt/trusted.gpg` keyring exists.

## Why it matters

Keys there are trusted for every repository, which weakens per-repository `Signed-By` scoping.

## Evidence example

```text
/etc/apt/trusted.gpg.d/dgx_debian_prod.gpg: no owning package
```

## What to do

Move each key next to its repository (for example `/etc/apt/keyrings/`) and reference it with `Signed-By`.

## False positives

Keys installed by a package and later renamed lose their owner.
