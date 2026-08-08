"""
LangChain tool definitions for the PrintFlow assistant.
"""

from langchain_core.tools import tool

# Do not change this dict (per task spec).
FEATURE_PLAN_MAP: dict[str, list[str]] = {
    "api_access":         ["pro", "enterprise"],
    "webhooks":           ["pro", "enterprise"],
    "vdp":                ["pro", "enterprise"],
    "physical_proofs":    ["pro", "enterprise"],
    "rush_turnaround":    ["pro", "enterprise"],
    "sso":                ["enterprise"],
    "custom_die_cutting": ["enterprise"],
    "foil_stamping":      ["enterprise"],
    "net_30_invoicing":   ["enterprise"],
    "unlimited_jobs":     ["enterprise"],
}


@tool
def check_tier_feature(feature: str, tier: str) -> bool:
    """
    Check whether a PrintFlow subscription feature is available on a given plan tier.

    Call this tool whenever the user asks about which plans include a specific feature,
    or whether a feature is available on their current plan.

    Args:
        feature: Feature key. One of: api_access, webhooks, vdp, physical_proofs,
                 rush_turnaround, sso, custom_die_cutting, foil_stamping,
                 net_30_invoicing, unlimited_jobs.
        tier: Subscription tier. One of: starter, pro, enterprise.

    Returns:
        True if the feature is included in the tier, False otherwise.
    """
    return tier.lower() in FEATURE_PLAN_MAP.get(feature.lower(), [])
