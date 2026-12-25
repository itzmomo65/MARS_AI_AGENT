"""Approval-gated, isolated MARS self-upgrade workflow."""

from mars.upgrades.manager import UpgradeError, UpgradeManager, UpgradeProposal

__all__ = ["UpgradeError", "UpgradeManager", "UpgradeProposal"]
