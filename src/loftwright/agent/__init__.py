"""Scoped agent read and staged-edit tools."""

from loftwright.agent.tools import (
    StagedProposal,
    accept_staged_edit,
    inspect_revision,
    propose_staged_edit,
)

__all__ = [
    "StagedProposal",
    "accept_staged_edit",
    "inspect_revision",
    "propose_staged_edit",
]
