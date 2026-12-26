"""Compatibility entry point for a local-only Ollama proposal.

Use an installed local model and a trusted daemon started with OLLAMA_NO_CLOUD=1.
"""
from .providers import _MAX_RESPONSE, propose as _propose


def propose(packet: dict, *, model: str, timeout: float = 60.0) -> dict:
    """Request one loopback proposal, without submitting or executing it."""
    return _propose(packet, {"kind": "ollama", "model": model, "timeout": timeout})
