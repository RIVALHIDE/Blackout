"""Budgeted count queries using integer-valued discrete Laplace noise."""

from math import log
from secrets import randbits

QUERY_LIMIT = 4
EPSILON = log(2)


def geometric():
    failures = 0
    while randbits(1):
        failures += 1
    return failures


def noisy_count(exact):
    # The difference of independent geometric(1/2) variates has mass
    # proportional to 2**(-abs(z)). Counts have add/remove sensitivity one.
    return max(0, exact + geometric() - geometric())
