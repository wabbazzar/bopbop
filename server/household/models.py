"""Operator-owned model allowlist, loaded by both household workers."""
import json
import os
import re


def configuration():
    raw = os.getenv("BOPBOP_HOME_MODELS")
    models = json.loads(raw) if raw is not None else {
        "qwen3:4b": "Qwen 3 · 4B",
        "gemma3:12b": "Gemma 3 · 12B",
        "gpt-oss:20b": "GPT-OSS · 20B",
    }
    if not isinstance(models, dict) or not models or any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", key)
        or key.startswith("cloud:")
        or not isinstance(label, str) or not 1 <= len(label.strip()) <= 80
        for key, label in models.items()
    ):
        raise ValueError("Expected a nonempty map of model IDs to display names")
    vision = os.getenv("BOPBOP_HOME_VISION_MODEL", "" if raw else "gemma3:12b")
    if vision and vision not in models:
        raise ValueError("Vision model must be in BOPBOP_HOME_MODELS")
    return models, vision


MODELS, VISION = configuration()


# Reserved IDs can never be passed to the local inference bridge.
CLOUD = {
    "cloud:claude": "Claude · Claude plan",
    "cloud:codex": "Codex · ChatGPT plan",
    "cloud:oss": "OpenRouter · GPT-OSS 120B",
    "cloud:llama": "OpenRouter · Llama 3.3 70B",
}
ROUTER = {"cloud:oss": "openai/gpt-oss-120b", "cloud:llama": "meta-llama/llama-3.3-70b-instruct"}


def provider(model):
    return "openrouter" if model in ROUTER else model.removeprefix("cloud:")


def choices(member):
    members = os.getenv("BOPBOP_HOME_CLOUD_MEMBERS")
    allowed = members.split() if members is not None else [os.getenv("BOPBOP_HOME_CLOUD_OWNER")]
    if not member or member not in allowed:
        return {}
    enabled = os.getenv("BOPBOP_HOME_CLOUD", "").split()
    return {k: v for k, v in CLOUD.items() if provider(k) in enabled}
