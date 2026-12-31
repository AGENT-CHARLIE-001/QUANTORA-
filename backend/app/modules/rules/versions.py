"""Which stored rule version applied at an instant."""

from collections.abc import Iterable
from datetime import datetime

from app.contracts.common import Wire
from app.contracts.investigations import Source
from app.contracts.portfolio import RuleVersion
from app.modules.analytics.amounts import RecordError, visible


class CitedRule(Wire):
    """A rule version and the report source that cites it. The source time is when it took effect."""

    source: Source
    rule: RuleVersion


def effective_rule(
    rules: Iterable[CitedRule], at: datetime, version: int | None = None
) -> CitedRule | None:
    """The latest version effective and visible at this instant. A later edit never counts.

    With version, that one, if it was effective and visible then. Raises RecordError when the
    version found is given with two contents. Of equal copies the lowest source ID is cited.
    """
    known = [
        cited
        for cited in sorted(rules, key=lambda cited: cited.source.id)
        if datetime.fromisoformat(cited.rule.effective_at) <= at
        and visible(cited.source, at)
        and version in (None, cited.rule.version)
    ]
    found = max(
        known,
        key=lambda cited: (datetime.fromisoformat(cited.rule.effective_at), cited.rule.version),
        default=None,
    )
    if found and any(
        cited.rule.version == found.rule.version and cited.rule != found.rule for cited in known
    ):
        raise RecordError(f"Rule version {found.rule.version} is recorded twice.")
    return found
