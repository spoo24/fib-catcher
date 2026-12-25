"""One shared Sarvam client for voice and text."""

import os
from functools import lru_cache

from dotenv import load_dotenv
from sarvamai import SarvamAI


class KeyMissing(Exception):
    """SARVAM_API_KEY is not set."""


@lru_cache
def get_client():
    load_dotenv()
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise KeyMissing("SARVAM_API_KEY is missing from .env")
    return SarvamAI(api_subscription_key=key, timeout=20)
