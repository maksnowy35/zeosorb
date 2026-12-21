"""Pressure drop and bed lifting in a packed bed (Ergun 1952)."""
import numpy as np

G = 9.81   # m/s2


def ergun_coefficients(mu, rho, d_p: float, eps: float):
    """a, b in -dP/dz = a u + b u|u|, u superficial. The first term is viscous, the second inertial."""
    a = 150.0 * mu * (1.0 - eps) ** 2 / (eps**3 * d_p**2)
    b = 1.75 * rho * (1.0 - eps) / (eps**3 * d_p)
    return a, b


def pressure_gradient(u, mu, rho, d_p: float, eps: float):
    """-dP/dz [Pa/m] at superficial velocity u, with the sign of u."""
    a, b = ergun_coefficients(mu, rho, d_p, eps)
    return a * u + b * u * np.abs(u)


def minimum_fluidization(mu, rho, rho_grain: float, d_p: float, eps: float):
    """Superficial upward velocity [m/s] at which the pressure drop carries the weight of the bed.

    Uses the voidage of the packed bed; a bed about to fluidise is slightly looser, so this errs low.
    """
    a, b = ergun_coefficients(mu, rho, d_p, eps)
    weight = (1.0 - eps) * (rho_grain - rho) * G
    # root of b u^2 + a u = weight, written so that it does not cancel when b is small
    return 2.0 * weight / (a + np.sqrt(a**2 + 4.0 * b * weight))
