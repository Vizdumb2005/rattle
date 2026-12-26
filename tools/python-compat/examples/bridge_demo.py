import collections
import math


def main():
    counter = collections.Counter(["a", "b", "a"])
    top = counter.most_common(1)
    print("top", top)
    print("sqrt", math.sqrt(25))
    print("pi", math.pi)


main()
