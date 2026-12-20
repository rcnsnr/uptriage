"""Release-upgrade prompt report (ADR-022: uptriage never runs or offers a release upgrade)."""

from __future__ import annotations

import re

from uptriage.doctor.catalog import finding
from uptriage.doctor.inputs import DoctorInput
from uptriage.model import Finding

RELEASE_UPGRADES = "/etc/update-manager/release-upgrades"
_PROMPT = re.compile(r"^\s*Prompt\s*=\s*(\S+)\s*$", re.MULTILINE | re.IGNORECASE)
_OFFERING = {"lts", "normal"}


def check_release_prompt(data: DoctorInput) -> list[Finding]:
    text = data.fs.read_text(RELEASE_UPGRADES)
    if text is None:
        return []
    values = _PROMPT.findall(text)
    prompt = values[-1].casefold() if values else "lts"
    if prompt not in _OFFERING:
        return []
    source = f"Prompt={values[-1]}" if values else "no Prompt setting (Ubuntu defaults to lts)"
    evidence = [f"{RELEASE_UPGRADES}: {source}"]
    if data.system.dgx_release:
        evidence.append("DGX OS follows NVIDIA's OTA schedule, not Ubuntu's release schedule")
    return [finding("UPT-REL-001", evidence)]


CHECKS = (check_release_prompt,)
