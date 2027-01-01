"""One-dimensional heat conduction with fixed endpoint temperatures.

Solve du/dt = diffusivity * d²u/dx² on [0, length] in consistent units.
If length is in metres and duration in seconds,
diffusivity is in square metres per second. Temperatures may use any
common scale. The returned samples lie on the same uniform grid as the
input, including both endpoints.

Centred spatial differences and Crank–Nicolson time integration give
O(dx**2 + dt**2) error for smooth compatible data, before roundoff
dominates. For a discrete mode with decay rate k, each step multiplies
its amplitude by (1 - k*dt/2)/(1 + k*dt/2). Stiff modes can alternate
sign and decay slowly, so stability alone does not guarantee accuracy
or prevent overshoot. Computation uses binary floats. Extremely small
changes can round away, particularly for data spanning many orders
of magnitude. Each step uses linear work and storage in the grid size.

With just one interior sample, both endpoints affect it.

>>> solve([10, 10, 30], 2, 1, 1, 1)
[10.0, 20.0, 30.0]

For a unit rod with unit diffusivity the initial sine wave decays by
exp(-pi**2 * t). Halving both spacings should roughly quarter the error.

>>> from math import exp, pi, sin
>>> def error(n):
...     wave = [0.0] + [sin(pi*i/n) for i in range(1, n)] + [0.0]
...     result = solve(wave, 1, 1, 0.1, n)
...     return max(abs(v - u*exp(-pi**2*0.1)) for u, v in zip(wave, result))
>>> 3.9 < error(20) / error(40) < 4.1
True
"""

from fractions import Fraction
from math import isfinite, ldexp


def _number(value):
    """Convert a built-in real value, rejecting booleans and out-of-range ints."""
    if type(value) not in (int, float):
        raise ValueError("expected a built-in int or float")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError("number outside floating-point range") from exc
    if not isfinite(value):
        raise ValueError("all numbers must be finite")
    return value


def _weight(length, diffusivity, duration, steps, intervals):
    # Form r = diffusivity * dt / dx**2 exactly just once. This avoids
    # overflow or underflow in intermediate products when r itself fits.
    ratio = (Fraction(diffusivity) * Fraction(duration) * intervals**2
             / (Fraction(length)**2 * steps))
    try:
        r = float(ratio)
    except OverflowError as exc:
        raise ValueError("diffusion coefficient out of range") from exc
    if not isfinite(r) or r / 2 == 0:
        raise ValueError("diffusion coefficient out of range")
    return r / (1 + r)


def solve(initial, length, diffusivity, duration, steps):
    """Return a new list of floating-point temperatures at the given duration.

    Supply a list or tuple of 3 to 10001 samples including the fixed
    ends. Samples and physical inputs must be finite built-in ints or
    floats. The step count must be a built-in int. Length and
    diffusivity must be positive and duration nonnegative. Use 1 to
    100000 equal time steps, with at most 20000000 interior node updates.
    Invalid arguments and unrepresentable results raise ValueError.
    """
    if not isinstance(initial, (list, tuple)) or not 3 <= len(initial) <= 10001:
        raise ValueError("expected a list or tuple of 3 to 10001 temperatures")
    n = len(initial) - 2
    if type(steps) is not int or not 1 <= steps <= 100000 or n * steps > 20000000:
        raise ValueError("invalid step count or too many node updates")
    length, diffusivity, duration = map(_number, (length, diffusivity, duration))
    if length <= 0 or diffusivity <= 0 or duration < 0:
        raise ValueError("require positive length and diffusivity, nonnegative duration")
    u = [_number(value) for value in initial]
    if duration == 0:
        return u

    # For the unscaled second difference D and increment d = u_new - u,
    # Crank–Nicolson gives (I - r D/2) d = r D u. Divide by 1+r for
    # a unit diagonal and off-diagonals -a. Both ends enter D u, even
    # when n == 1. The increments at the two ends are always zero.
    weight = _weight(length, diffusivity, duration, steps, n + 1)
    a = weight / 2
    # Thomas elimination has the same pivots on every step.
    inverse = [0.0] * (n + 2)
    for j in range(1, n + 1):
        inverse[j] = 1.0 / (1.0 - a * a * inverse[j - 1])

    # Leave headroom for the differences and elimination on extreme data.
    # Power-of-two scaling keeps ordinary binary significands unchanged.
    scaled = max(map(abs, u)) > 2.0**960
    if scaled:
        left, right = u[0], u[-1]
        u = [ldexp(value, -64) for value in u]

    d = [0.0] * (n + 2)
    for _ in range(steps):
        for j in range(1, n + 1):
            second = (u[j - 1] - u[j]) + (u[j + 1] - u[j])
            d[j] = (weight * second + a * d[j - 1]) * inverse[j]
        for j in range(n, 0, -1):
            d[j] += a * inverse[j] * d[j + 1]
            u[j] += d[j]

    if scaled:
        try:
            for j in range(1, n + 1):
                u[j] = ldexp(u[j], 64)
        except OverflowError as exc:
            raise ValueError("temperature outside floating-point range") from exc
        u[0], u[-1] = left, right
    if not all(map(isfinite, u)):
        raise ValueError("nonfinite temperature")
    return u
