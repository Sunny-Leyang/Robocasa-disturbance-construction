"""RPCL CPU deterministic candidate search v1 (isolated, CPU-only)."""
from .core import VERSION, legal_events, plan, fingerprint
from .supplier import generate_all
__all__ = ["VERSION", "legal_events", "plan", "fingerprint", "generate_all"]
