import numpy as np
import pytest

from app.core import hydraulics as h

AIR = dict(mu=1.8e-5, rho=1.2, d_p=3e-3, eps=0.4)


def test_ergun_hand_calculation():
    # u = 0.5 m/s: 150 mu (1-e)^2 u / (e^3 d^2) = 843.75, 1.75 rho (1-e) u^2 / (e^3 d) = 1640.6
    assert h.pressure_gradient(0.5, **AIR) == pytest.approx(843.75 + 1640.625, rel=1e-6)


def test_gradient_follows_the_flow_direction():
    assert h.pressure_gradient(-0.2, **AIR) == pytest.approx(-h.pressure_gradient(0.2, **AIR))


def test_limits():
    # slow: linear in u; fast: quadratic
    slow = h.pressure_gradient(np.array([1e-5, 2e-5]), **AIR)
    fast = h.pressure_gradient(np.array([1e3, 2e3]), **AIR)
    assert slow[1] / slow[0] == pytest.approx(2.0, rel=1e-3)
    assert fast[1] / fast[0] == pytest.approx(4.0, rel=1e-2)


def test_minimum_fluidization_carries_the_bed():
    u = h.minimum_fluidization(rho_grain=1100.0, **AIR)
    weight = (1 - AIR["eps"]) * (1100.0 - AIR["rho"]) * h.G
    assert h.pressure_gradient(u, **AIR) == pytest.approx(weight, rel=1e-9)
    assert 0.5 < u < 1.5       # 3 mm grains in air: around 1 m/s
