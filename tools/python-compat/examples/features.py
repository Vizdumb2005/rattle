from dataclasses import dataclass


@dataclass
class Vec:
    x: int
    y: int = 0

    def norm2(self):
        return self.x * self.x + self.y * self.y


class Animal:
    def __init__(self, name):
        self.name = name

    def speak(self):
        return f"{self.name} speaks"


class Dog(Animal):
    def speak(self):
        return f"{self.name} barks"


class Cat(Animal):
    pass


def total(*nums, scale=1):
    out = 0
    for n in nums:
        out += n
    return out * scale


def greet(name, punctuation="!"):
    return "hello " + name + punctuation


def main():
    a = Vec(3, 4)
    b = Vec(x=1, y=2)
    print("dataclass", a.norm2(), b.norm2(), a.x, b.y)
    print("inherit", Animal("Rex").speak(), Dog("Rex").speak(), Cat("Mia").speak())
    print("total", total(1, 2, 3), total(1, 2, 3, scale=2))
    print("greet", greet("Ada"), greet("Ada", punctuation="?"))

    nums = [3, 1, 2]
    nums.append(4)
    nums.sort()
    print("list", nums, len(nums), nums[0], nums[-1], nums[1:3], nums[::-1])
    d = {"a": 1, "b": 2}
    d["c"] = 3
    print("dict", d, d["a"], d.get("z", 9), d.keys())
    print("str", "hello".upper(), "hello".replace("l", "x"), "abc"[1], "abcdef"[1:4])
    squares = [i * i for i in range(6) if i % 2 == 1]
    pairs = {i: i * i for i in range(3)}
    print("comp", squares, pairs)
    print("builtins", sum([1, 2, 3]), min([3, 1, 2]), max([3, 1, 2]), sorted([3, 1, 2]))
    print("fstring", f"{a.x}+{a.y}={a.norm2()}")
    print("bool", isinstance(a, Vec), isinstance(a, Animal), 1 == 1.0, 1 is 1)


main()
