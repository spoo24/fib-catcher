"""Limits that protect the Sarvam credit once the game is online. See config.py.

Counts are kept in memory, so a restart clears them. Keep only a small Sarvam balance as well.
"""

import ipaddress
import threading
from collections import Counter

import config
import usage

_visits = Counter()  # visitor -> matches started today
_day = None
_lock = threading.Lock()


def visitor(request):
    """Tell visitors apart by internet address, which is the same in a private window."""
    # Cloudflare sits in front of Render and sets this. X-Forwarded-For can be faked.
    address = request.headers.get("cf-connecting-ip") or (
        request.client.host if request.client else "")
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if parsed.version == 6:  # one home has a whole block of these addresses
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return address


def refusal(request):
    """Count a new match. Return why it is refused, or None if it may start."""
    global _day
    if not config.ONLINE:
        return None
    if usage.spent_today() >= config.DAILY_BUDGET:
        return "The AI teacher has finished teaching for today. Come back tomorrow!"
    who = visitor(request)
    with _lock:
        if _day != usage.today():
            _day = usage.today()
            _visits.clear()
        if _visits[who] >= config.MATCHES_PER_VISITOR:
            return f"You have played {config.MATCHES_PER_VISITOR} matches today. Come back tomorrow!"
        _visits[who] += 1
    return None
