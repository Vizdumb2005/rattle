"""Localhost JSON-lines bridge that runs real CPython for Rattle programs.

The bridge lets converted Rattle programs call any installed Python package,
including packages with C extensions. It listens on 127.0.0.1 only. There is
no authentication: run it only while you trust the local programs that can
connect to it.
"""

from __future__ import annotations

import importlib
import json
import math
import socketserver
from typing import Any


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 7878
MAX_LINE = 2_000_000


class BridgeError(Exception):
    pass


class PythonBridge:
    """Holds Python handles and evaluates bridge requests."""

    def __init__(self, allow_prefixes: list[str] | None = None) -> None:
        self.handles: dict[int, Any] = {}
        self.next_handle = 1
        self.allow_prefixes = allow_prefixes or []

    def _allowed(self, module_name: str) -> bool:
        if not self.allow_prefixes:
            return True
        if module_name == "builtins":
            return True
        for prefix in self.allow_prefixes:
            if module_name == prefix or module_name.startswith(prefix + "."):
                return True
        return False

    def _store(self, value: Any) -> int:
        handle = self.next_handle
        self.next_handle += 1
        self.handles[handle] = value
        return handle

    def _import(self, module_name: str) -> Any:
        if not self._allowed(module_name):
            raise BridgeError(f"module {module_name!r} is not in the allow list")
        return importlib.import_module(module_name)

    def encode(self, value: Any) -> Any:
        if value is None or isinstance(value, (bool, int, str)):
            return value
        if isinstance(value, float):
            if math.isnan(value) or math.isinf(value):
                raise BridgeError("non-finite float cannot cross the JSON bridge")
            return value
        if type(value) in (bytes, bytearray):
            return {"__py_bytes__": list(value)}
        if type(value) is list:
            return [self.encode(item) for item in value]
        if type(value) is tuple:
            return {"__py_tuple__": [self.encode(item) for item in value]}
        if type(value) in (set, frozenset):
            return {"__py_set__": [self.encode(item) for item in value]}
        if type(value) is dict:
            if all(isinstance(key, str) for key in value):
                return {key: self.encode(item) for key, item in value.items()}
            return {
                "__py_dict__": [
                    [self.encode(key), self.encode(item)]
                    for key, item in value.items()
                ]
            }
        if isinstance(value, type):
            return {"__py_type__": self.encode(value.__name__)}
        if isinstance(value, (str, int, float, bool)):
            return value
        return {"__py_handle__": self._store(value)}

    def decode(self, value: Any) -> Any:
        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        if isinstance(value, list):
            return [self.decode(item) for item in value]
        if isinstance(value, dict):
            if set(value.keys()) == {"__py_handle__"}:
                handle = int(value["__py_handle__"])
                if handle not in self.handles:
                    raise BridgeError(f"unknown handle {handle}")
                return self.handles[handle]
            if set(value.keys()) == {"__py_tuple__"}:
                return tuple(self.decode(item) for item in value["__py_tuple__"])
            if set(value.keys()) == {"__py_set__"}:
                return set(self.decode(item) for item in value["__py_set__"])
            if set(value.keys()) == {"__py_bytes__"}:
                return bytes(int(item) for item in value["__py_bytes__"])
            if set(value.keys()) == {"__py_dict__"}:
                result = {}
                for key, item in value["__py_dict__"]:
                    result[self.decode(key)] = self.decode(item)
                return result
            if set(value.keys()) == {"__py_type__"}:
                name = self.decode(value["__py_type__"])
                return getattr(importlib.import_module("builtins"), name, None)
            return {key: self.decode(item) for key, item in value.items()}
        raise BridgeError("unsupported JSON value from the Rattle bridge")

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any]:
        try:
            if not isinstance(request, dict):
                raise BridgeError("request must be a JSON object")
            op = request.get("op")
            args = self.decode(request.get("args", []))
            if not isinstance(args, list):
                raise BridgeError("args must be a list")
            raw_kwargs = self.decode(request.get("kwargs", {}))
            if raw_kwargs is None:
                raw_kwargs = {}
            if not isinstance(raw_kwargs, dict):
                raise BridgeError("kwargs must be an object")
            kwargs = {}
            for key, item in raw_kwargs.items():
                if not isinstance(key, str):
                    raise BridgeError("keyword names must be strings")
                kwargs[key] = item

            if op == "ping":
                result = "pong"
            elif op == "call":
                module_name = str(request.get("module", ""))
                name = str(request.get("name", ""))
                module = self._import(module_name)
                function = getattr(module, name)
                if not callable(function):
                    raise BridgeError(f"{module_name}.{name} is not callable")
                result = function(*args, **kwargs)
            elif op == "method":
                handle = int(request.get("handle", 0))
                if handle not in self.handles:
                    raise BridgeError(f"unknown handle {handle}")
                target = self.handles[handle]
                name = str(request.get("name", ""))
                method = getattr(target, name)
                if not callable(method):
                    raise BridgeError(f"{type(target).__name__}.{name} is not callable")
                result = method(*args, **kwargs)
            elif op == "attr":
                module_name = str(request.get("module", ""))
                name = str(request.get("name", ""))
                module = self._import(module_name)
                result = getattr(module, name)
            elif op == "handle_attr":
                handle = int(request.get("handle", 0))
                if handle not in self.handles:
                    raise BridgeError(f"unknown handle {handle}")
                target = self.handles[handle]
                name = str(request.get("name", ""))
                result = getattr(target, name)
            else:
                raise BridgeError(f"unknown bridge operation {op!r}")

            return {"ok": True, "result": self.encode(result)}
        except BaseException as exc:  # Keep the server alive on Python errors.
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            return {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }


class _BridgeRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        server: BridgeTCPServer = self.server  # type: ignore[assignment]
        while True:
            line = self.rfile.readline(MAX_LINE + 1)
            if not line:
                return
            if len(line) > MAX_LINE:
                response = {"ok": False, "error": "request line is too long"}
            else:
                try:
                    decoded_line = line.decode("utf-8")
                    request = json.loads(decoded_line)
                except Exception as exc:
                    response = {"ok": False, "error": f"invalid JSON: {exc}"}
                else:
                    response = server.bridge.handle_request(request)
            payload = json.dumps(
                response,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8") + b"\n"
            try:
                self.wfile.write(payload)
                self.wfile.flush()
            except OSError:
                return


class BridgeTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host: str, port: int, bridge: PythonBridge) -> None:
        self.bridge = bridge
        super().__init__((host, port), _BridgeRequestHandler)


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    allow_prefixes: list[str] | None = None,
) -> BridgeTCPServer:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise BridgeError("the bridge must bind to a loopback address")
    return BridgeTCPServer(host, port, PythonBridge(allow_prefixes))


def serve(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    allow_prefixes: list[str] | None = None,
) -> None:
    server = create_server(host, port, allow_prefixes)
    actual_host, actual_port = server.server_address[0], server.server_address[1]
    print(f"pyrattle bridge listening on {actual_host}:{actual_port}", flush=True)
    if not allow_prefixes:
        print("warning: all installed Python modules are callable by local clients", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("pyrattle bridge stopped", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
