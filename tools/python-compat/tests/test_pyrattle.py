import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from pyrattle import convert_source, create_server
from pyrattle.converter import ConvertError

ROOT = Path(__file__).resolve().parents[1]


def send_lines(port: int, requests: list[dict]) -> list[dict]:
    responses = []
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        handle = sock.makefile("rwb")
        for request in requests:
            handle.write(json.dumps(request).encode("utf-8") + b"\n")
            handle.flush()
            line = handle.readline()
            responses.append(json.loads(line.decode("utf-8")))
    return responses


class BridgeTests(unittest.TestCase):
    def test_call_and_handles(self):
        server = create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            responses = send_lines(
                port,
                [
                    {"op": "ping"},
                    {"op": "call", "module": "math", "name": "sqrt", "args": [9], "kwargs": {}},
                    {"op": "call", "module": "collections", "name": "Counter", "args": [["a", "b", "a"]], "kwargs": {}},
                ],
            )
            self.assertTrue(responses[0]["ok"])
            self.assertEqual(responses[0]["result"], "pong")
            self.assertTrue(responses[1]["ok"])
            self.assertEqual(responses[1]["result"], 3.0)
            self.assertTrue(responses[2]["ok"])
            handle = responses[2]["result"]["__py_handle__"]
            method_response = send_lines(
                port,
                [{"op": "method", "handle": handle, "name": "most_common", "args": [1], "kwargs": {}}],
            )[0]
            self.assertTrue(method_response["ok"])
            first = method_response["result"][0]
            self.assertEqual(first["__py_tuple__"], ["a", 2])
            error_response = send_lines(
                port,
                [{"op": "call", "module": "math", "name": "sqrt", "args": [-1], "kwargs": {}}],
            )[0]
            self.assertFalse(error_response["ok"])
            self.assertIn("ValueError", error_response["error"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_allow_prefix(self):
        server = create_server("127.0.0.1", 0, allow_prefixes=["math"])
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            response = send_lines(
                port,
                [{"op": "call", "module": "collections", "name": "Counter", "args": [], "kwargs": {}}],
            )[0]
            self.assertFalse(response["ok"])
            self.assertIn("allow list", response["error"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


class ConvertTests(unittest.TestCase):
    def test_convert_example_package_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pycalc_rattle"
            report = convert_source(
                source=str(ROOT / "examples" / "pycalc"),
                output_dir=out,
                binary=True,
            )
            self.assertEqual(report["root_kind"], "binary")
            self.assertEqual(report["summary"]["modules"], 3)
            self.assertEqual(report["summary"]["partial"], 0)
            self.assertTrue((out / "src" / "main.rs").is_file())
            self.assertTrue((out / "src" / "ops.rs").is_file())
            self.assertTrue((out / "src" / "models.rs").is_file())
            self.assertTrue((out / "src" / "pyrt.rs").is_file())
            self.assertTrue((out / "src" / "dispatch.rs").is_file())
            self.assertTrue((out / "BUILD.bazel").is_file())
            stored = json.loads((out / "compat_report.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["crate_name"], "pycalc")
            main = (out / "src" / "main.rs").read_text(encoding="utf-8")
            self.assertIn("pub mod ops;", main)
            self.assertIn("pub mod models;", main)
            self.assertIn("fn main()", main)
            ops = (out / "src" / "ops.rs").read_text(encoding="utf-8")
            self.assertIn("pub fn factorial_kw", ops)
            self.assertIn("rpc_call(\"math\", \"sqrt\"", ops)
            models = (out / "src" / "models.rs").read_text(encoding="utf-8")
            self.assertIn("pub fn Point__new", models)
            self.assertIn("pub fn Point__m_norm", models)
            self.assertIn("pub fn Point__m_origin", models)
            dispatch = (out / "src" / "dispatch.rs").read_text(encoding="utf-8")
            self.assertIn("crate::models::Point__m_norm", dispatch)
            self.assertIn("is_a(obj, \"Point\")", dispatch)

    def test_convert_script_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sample.py"
            source.write_text(
                "import math\n\n"
                "def area(r):\n"
                "    return math.pi * r * r\n\n"
                "def main():\n"
                "    print(area(2))\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "sample_rattle"
            report = convert_source(source=str(source), output_dir=out, binary=False)
            self.assertEqual(report["root_kind"], "library")
            self.assertTrue((out / "src" / "lib.rs").is_file())
            lib = (out / "src" / "lib.rs").read_text(encoding="utf-8")
            self.assertIn("pub fn area_kw", lib)
            self.assertIn("rpc_attr(\"math\", \"pi\")", lib)

    def test_partial_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "partial.py"
            source.write_text(
                "def f(x):\n"
                "    try:\n"
                "        return x + 1\n"
                "    except Exception:\n"
                "        return 0\n\n"
                "def g(y):\n"
                "    return list(map(lambda z: z + 1, y))\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "partial_rattle"
            report = convert_source(source=str(source), output_dir=out)
            self.assertEqual(report["summary"]["partial"], 1)
            codes = {issue["code"] for issue in report["modules"][0]["issues"]}
            self.assertIn("try-partial", codes)
            self.assertIn("lambda-unsupported", codes)

    def test_missing_source(self):
        with self.assertRaises(ConvertError):
            convert_source(source="definitely_not_a_real_module_name_xyz", output_dir="/tmp/x")


if __name__ == "__main__":
    unittest.main()
