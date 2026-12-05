"""Shared offline M9 inference settings for the plan and Harbor host adapter."""

import re
from urllib.parse import urlsplit


MODEL_PROVIDERS = {"moonshotai/kimi-k3": "relace/fp4", "z-ai/glm-5.4": "primeintellect"}
LOOPBACK_KEY_NAME = "M9_LOOPBACK_API_KEY"
MAX_COMPLETION_TOKENS = 4096
BASE_PATH = re.compile(r"/m9/[a-z0-9][a-z0-9-]{0,63}/v1")


def check_loopback(base):
    if not isinstance(base, str):
        raise ValueError("M9 inference requires an explicit host loopback route")
    url = urlsplit(base)
    if (url.scheme != "http" or url.netloc != f"127.0.0.1:{url.port}" or not url.port
            or url.query or url.fragment or not BASE_PATH.fullmatch(url.path)):
        raise ValueError("M9 inference requires an exact host loopback route for one planned attempt")


def call_options(model):
    return {"max_tokens": MAX_COMPLETION_TOKENS, "num_retries": 0,
            "extra_body": {"provider": {"only": [MODEL_PROVIDERS[model]], "allow_fallbacks": False, "require_parameters": True},
                           "reasoning": {"effort": "high"}}}
