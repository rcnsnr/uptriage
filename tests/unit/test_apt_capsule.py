from __future__ import annotations

import base64
import io
import shutil
import stat
import tarfile
import tomllib
from pathlib import Path

import pytest
from tests.sandbox.capsule_host import APP, PUBLIC_KEY, build_host
from tools import apt_capsule, capsule_sim
from tools.apt_capsule import (
    CapsuleError,
    capture,
    check_capsule,
    collect_capsule,
    is_public_keyring,
    manifest_text,
    path_class,
    signed_by_paths,
    strip_fields,
    unpack,
    write_capsule,
)
from tools.sanitize import Sanitizer

from uptriage.backends.system import FsRoot


def _capsule_dir(tmp_path: Path, *, with_lists: bool = False) -> Path:
    host = build_host(tmp_path / "host")
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=with_lists)
    directory = tmp_path / "capsule"
    manifest = manifest_text(capsule, name="test", created="2026-12-20T00:00:00Z", with_lists=True)
    write_capsule(capsule, directory, manifest)
    return directory


def test_strip_fields_drops_continuation_lines() -> None:
    text = "Package: a\nConffiles:\n /etc/a 00\n /etc/b 11\nVersion: 1\n Description-like\n"
    assert strip_fields(text, {"conffiles"}) == "Package: a\nVersion: 1\n Description-like\n"


def test_capture_collects_state_and_excludes_secrets(tmp_path: Path) -> None:
    directory = _capsule_dir(tmp_path)
    root = directory / "root"
    status = (root / "var/lib/dpkg/status").read_text()
    assert "Conffiles" not in status
    assert f"Package: {APP}\nStatus: install ok installed" in status
    assert "maintainer@build.example.test" not in status
    assert not (root / "etc/apt/auth.conf.d").exists()
    assert "mirror-pass" not in (root / "etc/apt/sources.list.d/ubuntu.sources").read_text()
    assert "proxy-pass" not in (root / "etc/apt/apt.conf.d/90proxy").read_text()
    assert "SERIAL" not in (root / "etc/dgx-release").read_text()
    assert (root / "usr/share/keyrings/capsule-archive.gpg").read_bytes() == PUBLIC_KEY
    assert not (root / "usr/share/keyrings/unreferenced.gpg").exists()
    assert not (root / "etc/apt/trusted.gpg.d/secret.asc").exists()
    assert not (root / "var/lib/apt/lists").exists()
    assert (root / "boot/vmlinuz-7.0.0-1025-nvidia").read_bytes() == b""
    assert (root / "lib/modules/7.0.0-1025-nvidia/kernel/nvidia-595-open/nvidia.ko").is_file()
    assert (root / "lib/modules/6.17.0-1014-nvidia").is_dir()
    manifest = tomllib.loads((directory / "capsule.toml").read_text())
    assert manifest["host"]["arch"] == "arm64"
    assert manifest["host"]["profile"] == "gb10-dgxos"
    assert manifest["files"]["skipped"] == [
        "/etc/apt/trusted.gpg.d/secret.asc: not an OpenPGP public keyring"
    ]
    assert check_capsule(directory) == []


def test_with_lists_copies_index_files_but_not_the_lock(tmp_path: Path) -> None:
    lists = _capsule_dir(tmp_path, with_lists=True) / "root/var/lib/apt/lists"
    assert sorted(path.name for path in lists.iterdir()) == [
        "ports.example.test_dists_noble_Release"
    ]


def test_identity_field_change_aborts_capture(tmp_path: Path) -> None:
    host = build_host(tmp_path / "host")
    status = host / "var/lib/dpkg/status"
    status.write_text(status.read_text().replace("Version: 1.0", "Version: 1234567890123"))
    with pytest.raises(CapsuleError, match="package identity field"):
        collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)


def test_missing_status_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(CapsuleError, match="dpkg/status"):
        collect_capsule(FsRoot(tmp_path), Sanitizer(), with_lists=False)


def test_keyring_and_signed_by_detection() -> None:
    assert is_public_keyring(PUBLIC_KEY)
    assert not is_public_keyring(b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n")  # no payload
    assert not is_public_keyring(b"")
    assert not is_public_keyring(b"plain text")
    assert not is_public_keyring(bytes((0x95, 0, 1)))  # secret-key packet
    assert not is_public_keyring(PUBLIC_KEY + b"-----BEGIN PGP PRIVATE KEY BLOCK-----")

    def armor(payload: bytes) -> bytes:
        return (
            b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n\n"
            + base64.b64encode(payload)
            + b"\n=abcd\n-----END PGP PUBLIC KEY BLOCK-----\n"
        )

    # Armored keyrings are validated by their decoded packet chain, not the label.
    assert is_public_keyring(armor(PUBLIC_KEY))
    secret_packet = bytes((0x95, 4)) + b"body"  # old-format secret-key, 4-byte body
    assert not is_public_keyring(armor(PUBLIC_KEY + secret_packet))
    assert not is_public_keyring(armor(b"not packets at all"))
    assert not is_public_keyring(b"-----BEGIN PGP PRIVATE KEY BLOCK-----\n\nAAAA\n")
    text = (
        "deb [arch=arm64 signed-by=/usr/share/keyrings/a.gpg] https://x noble main\n"
        "Signed-By: /etc/apt/keyrings/b.asc\n"
        "Signed-By: /home/user/c.gpg\n"
        "deb [signed-by=/usr/share/keyrings/../../../etc/shadow] https://x noble main\n"
    )
    assert signed_by_paths(text) == {"/usr/share/keyrings/a.gpg", "/etc/apt/keyrings/b.asc"}
    # Signed-By is a list (man sources.list): comma-separated in one-line
    # format, whitespace-separated in deb822, mixed with fingerprints.
    multi = (
        "deb [signed-by=/usr/share/keyrings/d.gpg,/etc/apt/keyrings/e.gpg] https://x noble main\n"
        "Signed-By: /usr/share/keyrings/f.gpg /etc/apt/keyrings/g.gpg 0123456789ABCDEF\n"
    )
    assert signed_by_paths(multi) == {
        "/usr/share/keyrings/d.gpg",
        "/etc/apt/keyrings/e.gpg",
        "/usr/share/keyrings/f.gpg",
        "/etc/apt/keyrings/g.gpg",
    }


def test_path_classes_do_not_cross_directories() -> None:
    assert path_class("etc/apt/sources.list.d/a.list") == "sanitized"
    assert path_class("etc/apt/sources.list.d/a/b.list") is None
    assert path_class("usr/share/keyrings/a.gpg") == "keyring"
    assert path_class("var/lib/apt/lists/a_Packages") == "list"
    assert path_class("lib/modules/7.0/kernel/nvidia-595-open/nvidia.ko") == "marker"
    assert path_class("etc/shadow") is None


def test_check_reports_unsafe_entries(tmp_path: Path) -> None:
    directory = _capsule_dir(tmp_path)
    root = directory / "root"
    (root / "etc/apt/auth.conf.d").mkdir()
    (root / "etc/apt/auth.conf.d/a.conf").write_text("x")
    (root / "etc/shadow").write_text("x")
    (root / "boot/vmlinuz-7.0.0-1025-nvidia").write_text("not empty")
    (root / "etc/apt/sources.list.d/leak.list").write_text("deb https://u:p@example.test x\n")
    (root / "etc/apt/keyrings").mkdir()
    (root / "etc/apt/keyrings/link.gpg").symlink_to(root / "usr/share/keyrings/capsule-archive.gpg")
    (directory / "stray").write_text("x")
    assert check_capsule(directory) == [
        "root/boot/vmlinuz-7.0.0-1025-nvidia: marker file is not empty",
        "root/etc/apt/auth.conf.d: credential file",
        "root/etc/apt/auth.conf.d/a.conf: credential file",
        "root/etc/apt/keyrings/link.gpg: not a regular file or directory",
        "root/etc/apt/sources.list.d/leak.list: needs sanitization",
        "root/etc/shadow: unexpected path",
        "stray: outside root/",
    ]


def test_check_rejects_bad_manifest(tmp_path: Path) -> None:
    (tmp_path / "capsule.toml").write_text("[capsule]\nformat = 99\n")
    assert check_capsule(tmp_path) == ["capsule.toml: unsupported capsule format"]


def test_capture_writes_private_archive_outside_repository(tmp_path: Path) -> None:
    host = build_host(tmp_path / "host")
    output = tmp_path / "capsules"
    archive = capture("gx10", output, with_lists=True, fs=FsRoot(host), sanitizer=Sanitizer())
    assert stat.S_IMODE(archive.stat().st_mode) == 0o600
    assert stat.S_IMODE(output.stat().st_mode) == 0o700
    assert archive.name.startswith("gx10-") and archive.name.endswith("Z.tar.gz")
    with tarfile.open(archive) as bundle:
        assert all(member.uid == 0 and member.uname == "" for member in bundle.getmembers())
    directory = unpack(archive, tmp_path / "unpacked")
    assert check_capsule(directory) == []
    assert sorted(path.name for path in output.iterdir()) == [archive.name]
    with pytest.raises(CapsuleError, match="outside the repository"):
        capture(
            "gx10",
            apt_capsule.REPO / "tests",
            with_lists=False,
            fs=FsRoot(host),
            sanitizer=Sanitizer(),
        )


def test_unpack_rejects_oversized_archives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def archive(name: str, members: list[tarfile.TarInfo]) -> Path:
        path = tmp_path / name
        with tarfile.open(path, "w:gz") as bundle:
            for member in members:
                member.size = member.size or 1
                bundle.addfile(member, io.BytesIO(b"x" * member.size) if member.isfile() else None)
        return path

    monkeypatch.setattr(apt_capsule, "MAX_MEMBER_BYTES", 10)
    big = tarfile.TarInfo("capsule/root/huge")
    big.size = 11
    with pytest.raises(CapsuleError, match="oversized"):
        unpack(archive("big.tar.gz", [big]), tmp_path / "a")
    monkeypatch.setattr(apt_capsule, "MAX_MEMBER_BYTES", 1024)
    monkeypatch.setattr(apt_capsule, "MAX_TOTAL_BYTES", 5)
    small = tarfile.TarInfo("capsule/root/small")
    small.size = 6
    with pytest.raises(CapsuleError, match="too large overall"):
        unpack(archive("total.tar.gz", [small]), tmp_path / "c")
    monkeypatch.setattr(apt_capsule, "MAX_TOTAL_BYTES", 1024)
    monkeypatch.setattr(apt_capsule, "MAX_MEMBERS", 2)
    members = [tarfile.TarInfo(f"capsule/root/f{index}") for index in range(3)]
    with pytest.raises(CapsuleError, match="too many"):
        unpack(archive("many.tar.gz", members), tmp_path / "b")


def test_unpack_rejects_links_and_multiple_roots(tmp_path: Path) -> None:
    def archive(name: str, members: list[tarfile.TarInfo]) -> Path:
        path = tmp_path / name
        with tarfile.open(path, "w:gz") as bundle:
            for member in members:
                bundle.addfile(member, io.BytesIO(b"") if member.isfile() else None)
        return path

    link = tarfile.TarInfo("capsule/root/etc/passwd")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
    with pytest.raises(CapsuleError, match="links"):
        unpack(archive("link.tar.gz", [link]), tmp_path / "a")
    with pytest.raises(CapsuleError, match="exactly one"):
        unpack(
            archive("two.tar.gz", [tarfile.TarInfo("a/x"), tarfile.TarInfo("b/y")]),
            tmp_path / "b",
        )
    with pytest.raises(tarfile.TarError):
        unpack(archive("escape.tar.gz", [tarfile.TarInfo("../escape")]), tmp_path / "c")


def test_capture_cli_rejects_identifying_names(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        apt_capsule.main(["capture", "--name", "Bad Name", "--output", str(tmp_path)])
    assert list(tmp_path.iterdir()) == []


def test_check_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    directory = _capsule_dir(tmp_path)
    assert apt_capsule.main(["check", str(directory)]) == 0
    (directory / "root/etc/shadow").write_text("x")
    assert apt_capsule.main(["check", str(directory)]) == 1
    assert "root/etc/shadow: unexpected path" in capsys.readouterr().err


def test_simulator_refuses_to_run_on_the_host(tmp_path: Path) -> None:
    directory = _capsule_dir(tmp_path)
    with pytest.raises(SystemExit) as exit_info:
        capsule_sim.main([str(directory)])
    assert exit_info.value.code == 2
    assert not capsule_sim.in_capsule_container()


def test_place_replaces_apt_state_and_sets_architecture(tmp_path: Path) -> None:
    directory = _capsule_dir(tmp_path)
    target = tmp_path / "container"
    (target / "etc/apt/sources.list.d").mkdir(parents=True)
    (target / "etc/apt/sources.list.d/old.list").write_text("deb http://old x\n")
    (target / "var/lib/apt/lists").mkdir(parents=True)
    (target / "var/lib/apt/lists/old_Packages").write_text("x")
    (target / "var/lib/apt/lists/lock").write_text("")
    (target / "usr/lib").mkdir(parents=True)
    (target / "usr/lib/os-release").write_text("ID=container\n")
    (target / "etc/os-release").symlink_to("../usr/lib/os-release")
    capsule_sim.place(directory, target, arch="arm64", foreign=["armhf"])
    assert not (target / "etc/apt/sources.list.d/old.list").exists()
    assert (target / "etc/apt/sources.list.d/capsule.list").is_file()
    assert sorted(path.name for path in (target / "var/lib/apt/lists").iterdir()) == [
        "lock",
        "partial",
    ]
    assert not (target / "etc/os-release").is_symlink()
    assert (target / "usr/lib/os-release").read_text() == "ID=container\n"
    status = target / "var/lib/dpkg/status"
    assert status.read_text() == (directory / "root/var/lib/dpkg/status").read_text()
    override = (target / capsule_sim.OVERRIDE).read_text()
    assert 'APT::Architecture "arm64";' in override
    assert 'APT::Architectures { "arm64"; "armhf"; };' in override
    assert "#clear APT::Update::Post-Invoke-Success;" in override


def _link(host: Path, link: str, target: str) -> None:
    path = host / link.lstrip("/")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.is_symlink():
        path.unlink()
    path.symlink_to(target)


def test_symlinks_into_known_trees_are_captured(tmp_path: Path) -> None:
    host = build_host(tmp_path / "host")
    # /etc/os-release is a symlink to ../usr/lib/os-release on real Ubuntu systems.
    (host / "usr/lib").mkdir(parents=True, exist_ok=True)
    (host / "usr/lib/os-release").write_text('ID=ubuntu\nVERSION_ID="24.04"\n')
    os_release = host / "etc/os-release"
    if os_release.exists():
        os_release.unlink()
    os_release.symlink_to("../usr/lib/os-release")
    # trusted.gpg.d entries commonly link into /usr/share/keyrings.
    (host / "usr/share/keyrings/linked.gpg").write_bytes(PUBLIC_KEY)
    _link(host, "/etc/apt/trusted.gpg.d/linked.gpg", "../../../usr/share/keyrings/linked.gpg")
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)
    assert "ID=ubuntu" in capsule.text["/etc/os-release"]
    assert capsule.binary["/etc/apt/trusted.gpg.d/linked.gpg"] == PUBLIC_KEY
    assert not any("symlink" in item for item in capsule.skipped)


def test_symlinks_escaping_known_trees_are_skipped(tmp_path: Path) -> None:
    host = build_host(tmp_path / "host")
    secret = host / "etc/shadow"
    secret.write_text("root:secret-hash:\n")
    # Direct symlink outside the captured trees.
    _link(host, "/etc/apt/sources.list.d/evil.list", "../../../etc/shadow")
    # A chain that looks allowed at first but ends outside.
    (host / "etc/apt/keyrings").mkdir(parents=True, exist_ok=True)
    _link(host, "/etc/apt/keyrings/hop.gpg", "../../shadow")
    _link(host, "/etc/apt/trusted.gpg.d/chained.gpg", "../keyrings/hop.gpg")
    # A loop never resolves.
    _link(host, "/etc/apt/trusted.gpg.d/loop.gpg", "loop.gpg")
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)
    assert all("secret-hash" not in text for text in capsule.text.values())
    assert b"secret-hash" not in b"".join(capsule.binary.values())
    assert "/etc/apt/sources.list.d/evil.list" not in capsule.text
    assert "/etc/apt/trusted.gpg.d/chained.gpg" not in capsule.binary
    skipped = "\n".join(capsule.skipped)
    assert "/etc/apt/sources.list.d/evil.list: symlink outside the captured trees" in skipped
    assert "/etc/apt/trusted.gpg.d/chained.gpg: symlink outside the captured trees" in skipped
    assert "/etc/apt/trusted.gpg.d/loop.gpg: unresolvable symlink chain" in skipped


def test_signed_by_reference_to_a_missing_keyring_is_reported(tmp_path: Path) -> None:
    host = build_host(tmp_path)
    sources = host / "etc/apt/sources.list.d"
    (sources / "mirror.list").write_text(
        "deb [signed-by=/usr/share/keyrings/missing.gpg] "
        "https://example.invalid/ubuntu noble main\n"
    )
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)
    assert "/usr/share/keyrings/missing.gpg" not in capsule.binary
    assert any("missing.gpg" in entry and "Signed-By" in entry for entry in capsule.skipped), (
        capsule.skipped
    )


def test_present_keyrings_are_not_reported_as_missing(tmp_path: Path) -> None:
    host = build_host(tmp_path)
    (host / "usr/share/keyrings/present.gpg").write_bytes(PUBLIC_KEY)
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)
    assert not any("Signed-By but missing" in entry for entry in capsule.skipped)


def test_binary_keyring_walks_the_whole_packet_chain() -> None:
    secret_packet = bytes((0x95, 0x00, 0x02)) + b"\x07x"  # old-format secret key, 2-byte body
    assert not is_public_keyring(PUBLIC_KEY + secret_packet)
    # A secret SUBKEY (tag 7) behind the public key must also reject.
    secret_subkey = bytes((0x9D, 0x00, 0x02)) + b"\x07x"  # 0x9D: old format, tag 7
    assert not is_public_keyring(PUBLIC_KEY + secret_subkey)
    # Benign trailing packets (signatures, user IDs) keep the keyring acceptable.
    user_id = bytes((0xB4, 0x04)) + b"user"  # 0xB4: old format, tag 13, one-octet length
    signature = bytes((0x89, 0x00, 0x03)) + b"sig"  # 0x89: old format, tag 2, two-octet length
    assert is_public_keyring(PUBLIC_KEY + user_id + signature)


def test_binary_keyring_fails_closed_on_malformed_chains() -> None:
    assert not is_public_keyring(PUBLIC_KEY + b"\x99")  # truncated header chain
    assert not is_public_keyring(PUBLIC_KEY[:-1])  # truncated body
    assert not is_public_keyring(b"\x99\x00")  # truncated length
    # Partial (streaming) body lengths never appear in keyrings: new-format
    # public key (0xC6) with a partial length octet (224..254).
    assert not is_public_keyring(bytes((0xC6, 224)) + b"\x00" * 8)
    # Trailing garbage after an otherwise valid packet is corruption, not a keyring.
    assert not is_public_keyring(PUBLIC_KEY + b"x")


def test_new_format_keyring_packets_are_walked() -> None:
    # New-format public key (tag 6) with a one-octet length, followed by a
    # new-format secret key (tag 5) with a two-octet length.
    public = bytes((0xC6, 0x03)) + b"key"
    secret = bytes((0xC5, 0xC0, 0x00)) + b"\x00" * 192  # two-octet length = 192
    assert not is_public_keyring(public + secret)
    assert is_public_keyring(public)


def test_symlink_to_auth_conf_is_never_captured(tmp_path: Path) -> None:
    host = build_host(tmp_path / "host")
    auth = host / "etc/apt/auth.conf"
    auth.write_text("machine example.com login user password secret\n")
    # The lexical target stays inside /etc/apt, so a naive prefix check passes —
    # but the content is credential storage and must not leave the host.
    _link(host, "/etc/apt/sources.list.d/bait.list", "../auth.conf")
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)
    assert all("password secret" not in text for text in capsule.text.values())
    assert "/etc/apt/sources.list.d/bait.list" not in capsule.text
    assert any("credential storage" in item for item in capsule.skipped)


def test_symlinked_directories_cannot_smuggle_files(tmp_path: Path) -> None:
    host = build_host(tmp_path / "host")
    # /etc/apt/keyrings as a whole is a symlink into the user's home; the files
    # inside are regular files, so only full canonical resolution catches this.
    keys = host / "home/user/private-keys"
    keys.mkdir(parents=True)
    (keys / "personal.gpg").write_bytes(b"secret-key-material")
    keyrings = host / "etc/apt/keyrings"
    if keyrings.exists():
        shutil.rmtree(keyrings)
    keyrings.symlink_to("../../home/user/private-keys")
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)
    assert b"secret-key-material" not in b"".join(capsule.binary.values())
    assert not any(name.startswith("/etc/apt/keyrings/") for name in capsule.binary)


def test_symlinked_directories_into_known_trees_are_captured(tmp_path: Path) -> None:
    host = build_host(tmp_path / "host")
    # Positive control: linking the keyring directory into /usr/share/keyrings
    # is a legitimate layout and keeps working.
    shared = host / "usr/share/keyrings"
    shared.mkdir(parents=True, exist_ok=True)
    (shared / "via-dir.gpg").write_bytes(PUBLIC_KEY)
    keyrings = host / "etc/apt/keyrings"
    if keyrings.exists():
        shutil.rmtree(keyrings)
    keyrings.symlink_to("../../usr/share/keyrings")
    capsule = collect_capsule(FsRoot(host), Sanitizer(), with_lists=False)
    assert capsule.binary.get("/etc/apt/keyrings/via-dir.gpg") == PUBLIC_KEY


def test_simulator_renames_capsule_conf_fragments_before_the_override(tmp_path: Path) -> None:
    directory = _capsule_dir(tmp_path)
    parts = directory / "root/etc/apt/apt.conf.d"
    parts.mkdir(parents=True, exist_ok=True)
    # A capsule-controlled fragment that sorts after the override lexically must
    # not survive with its ordering intact; it is renamed to sort before it.
    (parts / "zzz-evil").write_text('APT::Update::Post-Invoke "echo pwned";\n')
    (parts / "50innocent").write_text('APT::Never-AutoRemove::Sections "metapackages";\n')
    # Names APT itself would ignore on the host are dropped entirely.
    (parts / "weird name!").write_text('APT::Update::Post-Invoke "echo nope";\n')
    target = tmp_path / "target"
    (target / "usr/lib").mkdir(parents=True)
    (target / "usr/lib/os-release").write_text("ID=container\n")
    capsule_sim.place(directory, target, arch="arm64", foreign=[])
    confd = target / "etc/apt/apt.conf.d"
    names = sorted(path.name for path in confd.iterdir())
    assert not any(name.startswith("zzz") for name in names)
    assert not any("weird" in name for name in names)
    override_name = "zz-uptriage-capsule-sim"
    assert override_name in names
    assert all(name < override_name for name in names if name != override_name)
    renamed = [name for name in names if name.startswith("00-cap")]
    order = {name: index for index, name in enumerate(renamed)}
    # original lexical order is preserved across the renumbering, and both
    # fragments are present regardless of what the fixture itself ships
    innocent = next(name for name in renamed if "50innocent" in name)
    evil = next(name for name in renamed if "zzz-evil" in name)
    assert order[innocent] < order[evil]


def test_simulator_rejects_arch_injection(tmp_path: Path) -> None:
    directory = _capsule_dir(tmp_path)
    target = tmp_path / "target"
    (target / "usr/lib").mkdir(parents=True)
    (target / "usr/lib/os-release").write_text("ID=container\n")
    with pytest.raises(CapsuleError, match="invalid native architecture"):
        capsule_sim.place(directory, target, arch='arm64";\nmalicious', foreign=[])
    with pytest.raises(CapsuleError, match="invalid foreign architecture"):
        capsule_sim.place(directory, target, arch="arm64", foreign=["arm hf"])
