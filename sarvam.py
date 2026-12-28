"""One shared Sarvam client for voice and text."""

import os
from functools import lru_cache

from dotenv import load_dotenv
from sarvamai import AsyncSarvamAI, SarvamAI


class KeyMissing(Exception):
    """SARVAM_API_KEY is not set."""


def _key():
    load_dotenv()
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise KeyMissing("SARVAM_API_KEY is missing from .env")
    return key


@lru_cache
def get_client():
    return SarvamAI(api_subscription_key=_key(), timeout=20)


@lru_cache
def get_live_client():
    """For live speech to text, which sends and receives at the same time."""
    return AsyncSarvamAI(api_subscription_key=_key(), timeout=20)
