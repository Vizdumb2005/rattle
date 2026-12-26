"""Small example package for pyrattle."""

from .ops import add, mul, factorial, distance
from .models import Point

VERSION = "1.0"


def describe():
    p = Point(3, 4)
    return p.norm()


if __name__ == "__main__":
    print("add", add(2, 3))
    print("mul", mul(4, 5))
    print("fact", factorial(5))
    p = Point(3, 4)
    print("norm", p.norm())
    print("describe", describe())
    print("distance", distance(0, 0, 3, 4))
