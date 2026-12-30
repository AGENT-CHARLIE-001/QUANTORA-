"""No market test may leave the machine. The guard is the one the provider probes use."""

from tests.probes.conftest import egress

__all__ = ["egress"]
