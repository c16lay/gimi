"""gimi: a pre-trade data firewall.

The name comes from 기미상궁, the court lady who tasted the king's food first.
gimi tastes a page before a trading model reads it.
"""

__version__ = "0.1.0"

# POLICY_VERSION changes whenever a threshold or a detector score changes.
# It is returned with every verdict, so an old verdict can always be traced
# back to the rules that produced it.
POLICY_VERSION = "2026-12-15"
