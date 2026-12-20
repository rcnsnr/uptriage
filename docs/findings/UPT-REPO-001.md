# UPT-REPO-001: The same repository is defined in more than one source file

[Türkçe](./UPT-REPO-001-tr.md)

Default severity: **WARNING**

## What

The same repository URI and suite are defined in more than one source file.

## Why it matters

APT warns about duplicate targets, and removing one file can leave the repository enabled unexpectedly.

## Evidence example

```text
https://dl.google.com/linux/chrome/deb stable: /etc/apt/sources.list.d/google-chrome-stable.list, /etc/apt/sources.list.d/google-chrome.list
```

## What to do

Keep one definition and delete the other.

## False positives

URIs are compared after removing a trailing slash; mirrors with different host names are not duplicates.
