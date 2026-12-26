# Python compatibility for Rattle

This directory contains a small tool that lets Rattle programs use Python code.
It has two parts:

1. **Converter:** `pyrattle convert` reads a Python file or package and writes a
   Rattle crate. Local Python modules become Rattle modules. The crate uses a
   dynamic `Value` runtime, so Python objects, lists, dicts, classes, and
   mutable aliases keep Python-like behavior.
2. **Bridge:** `pyrattle bridge` runs a localhost TCP server. Generated Rattle
   code calls this bridge for installed CPython packages, including packages
   with C extensions. Python objects that cannot cross JSON become handles, and
   later method calls run on the real Python object in the bridge process.

The converter is not a full Python implementation. It marks unsupported
language features in `compat_report.json` instead of hiding them. Pure-Python
packages can be translated where the converter supports the code. Other
packages stay in CPython and become callable from Rattle through the bridge.

## Requirements

- Python 3.10 or newer for the converter and bridge.
- A Rattle compiler to build the generated crate.
- No third-party Python package is needed by the tool itself.

## Quick start

Run the commands from this directory:

```bash
python3 -m pyrattle convert examples/pycalc -o /tmp/pycalc_rattle --bin --crate-name pycalc
python3 -m pyrattle bridge --port 7878 --allow-prefix math --allow-prefix collections
```

Build the generated crate with the Rattle compiler. The crate has
`BUILD.bazel` for rules_rattle, and a root source file at `src/main.rs` for a
binary crate or `src/lib.rs` for a library crate. With a prebuilt compiler that
uses `--library-crates`, a binary example looks like this:

```bash
cd /tmp/pycalc_rattle
rattle build --unproved --crate-name pycalc --output pycalc \
  --library-crates core,os,access,heap,global,alloc,std \
  core=$LIB/core.rti os=$LIB/os.rti access=$LIB/access.rti heap=$LIB/heap.rti \
  global=$LIB/global.rti alloc=$LIB/alloc.rti std=$LIB/std.rti \
  pycalc=src/main.rs,core,std
```

Set `LIB` to the directory that holds the `.rti` interface files. The command
matches the prebuilt x86-64 Linux compiler used for local checks; use your
normal project build path when you have a full Rattle toolchain.

Start the bridge before running a crate that calls CPython packages:

```bash
python3 -m pyrattle bridge --port 7878
./pycalc
```

The default bridge address written into generated code is `127.0.0.1:7878`.
Use `--bridge-address HOST:PORT` at conversion time to change it.

## Command line

```text
python3 -m pyrattle convert SOURCE [-o OUT] [--crate-name NAME] [--bin|--lib] [--bridge-address HOST:PORT]
python3 -m pyrattle bridge [--host HOST] [--port PORT] [--allow-prefix PREFIX]...
```

`SOURCE` can be a `.py` file, a package directory with `__init__.py`, a
directory without `__init__.py` (a synthetic package root is created), or an
importable module name.

Defaults:

- A single `.py` file becomes a binary crate with `src/main.rs`.
- A package becomes a library crate with `src/lib.rs`.
- `--bin` and `--lib` override the crate kind.
- `-o` defaults to `<source name>_rattle`.

## Output layout

```text
OUT/
  BUILD.bazel
  compat_report.json
  src/
    pyrt.rs          # dynamic Value runtime, builtins, JSON, bridge client
    dispatch.rs      # class method dispatch table
    main.rs          # binary root (or lib.rs for libraries)
    <module>.rs      # converted local Python modules
    <package>/mod.rs # nested package modules
```

`compat_report.json` records every converted module, its functions, classes,
globals, status (`converted` or `partial`), and all issues with line and column
numbers. The converter prints the same issues to standard error.

## What the converter handles

- Functions, default arguments, keyword-only arguments, `*args`, `**kwargs`.
- Return values, `if`/`elif`/`else`, `while`, `for`, `break`, `continue`,
  `pass`, `assert`, augmented assignment, tuple/list unpacking.
- Classes, instance attributes, constructors, inheritance between local
  classes, `staticmethod`, and basic `@dataclass` classes.
- Lists, tuples, dicts, sets, slices, indexing, assignment to items and
  attributes, list comprehension / set comprehension / dict comprehension.
- Arithmetic, comparisons (including chained comparisons), boolean operators,
  unary operators, f-strings, basic string formatting, `try` body and
  `finally` body (with a partial warning).
- Local module imports, relative imports, `from ... import ...`, and local
  wildcard imports.
- External imports through the bridge: `import math`, `from math import sqrt`,
  calls, attribute access, keyword arguments, and methods on returned handles.
- Many builtins: `print`, `len`, `range`, `sum`, `min`, `max`, `sorted`,
  `enumerate`, `zip`, `abs`, `round`, `int`, `float`, `str`,
  `bool`, `list`, `dict`, `set`, `tuple`, `isinstance`, and common list, dict,
  set, string, and byte methods.

## Known limits and partial conversions

The converter writes an issue for each construct below. A module with any issue
has status `partial` in the report.

- `try`/`except` handlers are not catchable at runtime. Only the `try` and
  `finally` bodies are converted.
- `with` bodies run directly. Context manager `__enter__` and `__exit__` calls
  are not generated.
- `lambda`, `yield`, `yield from`, and `match` are not supported.
- `async` functions run synchronously; `await` is dropped with a warning.
- Generator expressions are evaluated eagerly as lists.
- Decorators other than `staticmethod` and basic `dataclass` are ignored.
- `@property` getters are not called on attribute access. `@classmethod` is
  generated as an instance method.
- Exceptions from converted code stop the program with `pyrt::fail`; there is
  no Python exception value to catch.
- Mutable default argument values are evaluated on each call.
- Very large integers become floats with a warning.
- Starred unpacking in some assignment/dict-literal forms is not supported.
- The runtime is dynamic, not a proof-producing translation. Converted code
  should be tested, especially code with tricky aliasing or side effects.
- `__name__`, `__file__`, and `__doc__` have simple approximations.

## How external packages work

The bridge protocol is one JSON object per line over TCP on a loopback address.
Requests use one of these operations:

- `{"op":"ping"}`
- `{"op":"call","module":"math","name":"sqrt","args":[9],"kwargs":{}}`
- `{"op":"method","handle":1,"name":"most_common","args":[1],"kwargs":{}}`
- `{"op":"attr","module":"math","name":"pi"}`
- `{"op":"handle_attr","handle":1,"name":"value"}`

Values that JSON cannot carry directly use tags:

- `{"__py_handle__": N}` for an object held by the bridge process
- `{"__py_tuple__": [...]}`
- `{"__py_set__": [...]}`
- `{"__py_dict__": [[key, value], ...]}`
- `{"__py_bytes__": [0, 1, ...]}`
- `{"__py_type__": "name"}`

Objects such as `collections.Counter`, module-defined instances, file objects,
and extension objects become handles. A method call on a handle runs against the
same Python object. Handles live until the bridge process exits.

The Rattle runtime opens one TCP connection per call. It sends one JSON line
and reads one JSON line back. Python errors come back as `{"ok":false,...}` and
become a runtime failure in the Rattle program.

## Bridge security

- The bridge binds only to loopback (`127.0.0.1`, `localhost`, or `::1`).
- It has no authentication. Any local process that can connect can call any
  allowed Python module.
- By default all installed Python modules are callable. Use
  `--allow-prefix PACKAGE` one or more times to limit access. The `builtins`
  module stays allowed for basic type helpers.
- Do not expose the bridge port to a network. Do not run it while untrusted
  local code can connect.
- The bridge executes real Python code. Treat it as running Python with the
  same permissions as the bridge user.

## Tests

From this directory:

```bash
python3 -m unittest discover -s tests -v
```

The tests cover the bridge protocol, handle methods, allow-list mode, package
conversion, script conversion, report generation, and partial-conversion
issue reporting. The examples `examples/pycalc`, `examples/features.py`, and
`examples/bridge_demo.py` were also compiled with the prebuilt Rattle compiler
for x86-64 Linux and run locally; see the top-level report for the exact
commands and observed output.

## Directory contents

```text
pyrattle/
  cli.py            # command line entry points
  converter.py      # Python AST to Rattle converter
  bridge_server.py  # localhost CPython JSON-lines bridge
  runtime.rs.in     # Rattle runtime template with bridge address placeholder
examples/
  pycalc/           # small multi-module package
  features.py       # dataclasses, inheritance, comprehensions, builtins
  bridge_demo.py    # CPython handle and attribute calls
tests/
  test_pyrattle.py  # unit tests
pyproject.toml
README.md
```
