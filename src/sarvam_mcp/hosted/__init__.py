"""Hosted (remote, multi-tenant) mode: Streamable HTTP, per-request API keys,
upload refs in, signed download links out. See ``sarvam_mcp.hosted.app``."""

from sarvam_mcp.hosted.settings import HostedSettings, hosted_settings, is_hosted

__all__ = ["HostedSettings", "hosted_settings", "is_hosted"]
