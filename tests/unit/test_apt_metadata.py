from pathlib import Path

from uptriage.backends.apt_meta import SourceEntry, match_source_file, parse_source_files
from uptriage.backends.system import FsRoot


def test_repository_identity_includes_path_component_and_suite() -> None:
    vendor = SourceEntry(
        "/etc/apt/sources.list.d/vendor.sources",
        ("https://ppa.launchpadcontent.net/vendor/tools/ubuntu",),
        ("noble",),
        ("main",),
        "nvidia-vendor",
    )
    third_party = SourceEntry(
        "/etc/apt/sources.list.d/third.list",
        ("https://ppa.launchpadcontent.net/example/tools/ubuntu",),
        ("noble",),
        ("main",),
        None,
    )
    sources = [vendor, third_party]
    repository = third_party.uris[0] + "/"
    assert match_source_file(sources, repository, "noble", "main") == third_party
    assert match_source_file(sources, repository, "jammy", "main") is None
    assert match_source_file(sources, repository, "noble", "universe") is None
    assert match_source_file(sources, "https://ppa.launchpadcontent.net", "noble") is None


def test_parse_skips_disabled_source_and_source_only_entries(tmp_path: Path) -> None:
    source_dir = tmp_path / "etc/apt/sources.list.d"
    source_dir.mkdir(parents=True)
    (source_dir / "archive.sources").write_text(
        "Types: deb deb-src\nURIs: https://example.test/ubuntu\n"
        "  https://mirror.test/ubuntu\nSuites: noble\nComponents: main\n\n"
        "Types: deb-src\nURIs: https://src.test/ubuntu\n\n"
        "Types: deb\nURIs: https://disabled.test/ubuntu\nEnabled: no\n",
        encoding="utf-8",
    )
    (source_dir / "archive.list").write_text(
        "deb-src https://src.test/ubuntu noble main\n"
        "deb [arch=arm64] https://example.test/another noble main # comment\n",
        encoding="utf-8",
    )
    oneline, deb822 = parse_source_files(FsRoot(tmp_path))
    assert oneline.components == ("main",)
    assert deb822.uris == ("https://example.test/ubuntu", "https://mirror.test/ubuntu")


def test_public_uri_preserves_port_and_ipv6_and_drops_credentials() -> None:
    from types import SimpleNamespace

    from uptriage.backends.apt_meta import _public_uri

    candidate = SimpleNamespace(uri="https://mirror.example:8443/ubuntu/pool/x.deb")
    assert _public_uri(candidate) == "https://mirror.example:8443/ubuntu/pool/x.deb"
    candidate = SimpleNamespace(uri="https://[2001:db8::1]:8443/ubuntu/pool/x.deb")
    assert _public_uri(candidate) == "https://[2001:db8::1]:8443/ubuntu/pool/x.deb"
    candidate = SimpleNamespace(uri="https://user:secret@mirror.example/ubuntu/pool/x.deb")
    assert _public_uri(candidate) is None
    candidate = SimpleNamespace(uri="https://:secret@mirror.example/ubuntu/pool/x.deb")
    assert _public_uri(candidate) is None
    candidate = SimpleNamespace(uri="file:///mnt/ubuntu/pool/x.deb")
    assert _public_uri(candidate) is None
