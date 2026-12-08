from uptriage.backends.apt_sim import parse_simulation


def test_simulation_parses_actions_and_dispositions() -> None:
    result = parse_simulation(
        """Unknown informational message
The following upgrades have been deferred due to phasing:
  example-phase
The following packages have been kept back:
  example-kept
The following held packages will be changed:
  example-hold
The following packages will be DOWNGRADED:
  example-down
Inst example-down [1:2.0] (1:1.0 Test:noble [arm64])
Inst example-up [1.0~rc1] (1.0 Test:noble [arm64])
Inst example-new (1.0 Test:noble [arm64])
Purg example-remove:arm64 [1.0]
""",
        "E: Packages need to be removed but remove is disabled.",
        100,
    )
    assert result.exit_code == 100
    assert result.removal_required
    assert result.phased == ("example-phase",)
    assert result.kept_back == ("example-kept",)
    assert result.held_changed == ("example-hold",)
    assert result.downgraded_section == ("example-down",)
    assert [entry.action for entry in result.entries] == [
        "DOWNGRADE",
        "UPGRADE",
        "NEW_INSTALL",
        "REMOVE",
    ]
    assert result.removals()[0].arch == "arm64"
    assert result.entries[0].new_version == "1:1.0"
    assert not result.unparsed_lines


def test_unknown_change_record_is_exposed() -> None:
    result = parse_simulation("Inst unsupported-format\n", "", 0)
    assert result.unparsed_lines == ("Inst unsupported-format",)
    assert not result.entries


def test_empty_simulation() -> None:
    result = parse_simulation("", "", 0)
    assert result.exit_code == 0
    assert not result.entries


def test_simulation_parses_multiple_dependency_annotations_after_install() -> None:
    # Preserve the GX10 record structure with synthetic packages and versions.
    result = parse_simulation(
        "Inst example-first [1.0] (1.1 Test:noble [arm64])"
        " [example-a:arm64 example-b:arm64 example-c:arm64] [example-d:arm64 ]\n"
        "Inst example-second [2.0] (2.1 Test:noble [arm64])"
        " [example-a:arm64 example-b:arm64 example-c:arm64]"
        " [example-e:arm64 example-f:arm64 example-g:arm64] [example-d:arm64 ]\n",
        "",
        0,
    )

    assert not result.unparsed_lines
    assert [
        (entry.name, entry.action, entry.old_version, entry.new_version, entry.arch)
        for entry in result.entries
    ] == [
        ("example-first", "UPGRADE", "1.0", "1.1", "arm64"),
        ("example-second", "UPGRADE", "2.0", "2.1", "arm64"),
    ]


def test_simulation_keeps_incomplete_dependency_annotation_unparsed() -> None:
    line = "Inst example [1.0] (1.1 Test:noble [arm64]) [example-a:arm64] [incomplete"
    result = parse_simulation(line, "", 0)

    assert result.unparsed_lines == (line,)
    assert not result.entries
