"""Which stored rule version applied at an instant."""

from collections.abc import Iterable
from datetime import datetime

from app.contracts.common import Wire
from app.contracts.investigations import Source
from app.contracts.portfolio import RuleVersion
from app.modules.analytics.amounts import visible


class CitedRule(Wire):
    """A rule version and the report source that cites it. The source time is when it took effect."""

    source: Source
    rule: RuleVersion


def effective_rule(rules: Iterable[CitedRule], at: datetime) -> CitedRule | None:
    """The latest version effective and visible at this instant. A later edit never counts."""
    known = [
        cited
        for cited in rules
        if datetime.fromisoformat(cited.rule.effective_at) <= at and visible(cited.source, at)
    ]
    return max(
        known,
        key=lambda cited: (datetime.fromisoformat(cited.rule.effective_at), cited.rule.version),
        default=None,
    )
