from math import sqrt


def add(a, b):
    return a + b


def mul(a, b):
    return a * b


def factorial(n):
    result = 1
    for i in range(1, n + 1):
        result *= i
    return result


def distance(x1, y1, x2, y2):
    return sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)
