"""Impact estimation (plan 04 section 6).

Pure function over profile impact rules; first matching rule per impact
type wins, and multiple impacts may apply. SESSION_RESTART is only produced
on systems known to run a desktop. The caller supplies whether the installed
package ships a systemd unit.
"""

from __future__ import annotations

from uptriage.model import Impact, PackageUpdate, Plane
from uptriage.profiles import Profile, matches_any


def evaluate(
    update: PackageUpdate,
    profile: Profile,
    *,
    headless: bool | None,
    has_service_unit: bool = False,
) -> tuple[frozenset[Impact], tuple[str, ...]]:
    """Return (impacts, rule_ids) for one update."""
    if update.plane is Plane.FWUPD:
        extra = update.extra_dict()
        flags = extra.get("flags", "").replace(",", " ").split()
        impacts: set[Impact] = set()
        rules: list[str] = []
        if "needs-shutdown" in flags:
            impacts.add(Impact.SHUTDOWN)
            rules.append("IMPACT.FW.SHUTDOWN")
        if "needs-reboot" in flags:
            impacts.add(Impact.REBOOT)
            rules.append("IMPACT.FW.REBOOT")
        if not impacts:
            impacts.add(Impact.NONE)
            rules.append("IMPACT.NONE")
        return frozenset(impacts), tuple(rules)

    name = update.name.split(":", 1)[0]
    impacts = set()
    rules = []
    for rule in profile.impacts:
        if rule.only_when_not_headless and headless is not False:
            continue
        if matches_any(name, rule.exclude_globs):
            continue
        impact = Impact[rule.impact]
        if impact not in impacts and matches_any(name, rule.globs):
            impacts.add(impact)
            rules.append(rule.rule_id)

    if has_service_unit and Impact.SERVICE_RESTART not in impacts:
        impacts.add(Impact.SERVICE_RESTART)
        rules.append("IMPACT.SERVICE.UNIT")

    if not impacts:
        impacts.add(Impact.NONE)
        rules.append("IMPACT.NONE")
    return frozenset(impacts), tuple(rules)
