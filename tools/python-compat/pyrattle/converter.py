"""Python package and module to Rattle converter.

The converter emits a Rattle Rust-dialect crate with a dynamic ``Value``
runtime. Local Python modules are converted to Rattle modules directly.
Calls into installed CPython packages go through the localhost JSON bridge.
"""

from __future__ import annotations

import ast
import json
import importlib.util
import re
import tokenize
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


RUST_KEYWORDS = {
    "as", "async", "await", "break", "const", "continue", "crate", "dyn",
    "else", "enum", "extern", "false", "fn", "for", "if", "impl", "in",
    "let", "loop", "match", "mod", "move", "mut", "pub", "ref", "return",
    "self", "Self", "static", "struct", "super", "trait", "true", "type",
    "unsafe", "use", "where", "while", "abstract", "become", "box", "do",
    "final", "macro", "override", "priv", "typeof", "unsized", "virtual",
    "yield", "try", "gen",
}
TOP_RESERVED = RUST_KEYWORDS | {"pyrt", "dispatch", "main"}
LOCAL_RESERVED = RUST_KEYWORDS | {"pyrt", "dispatch", "self_"}
MODULE_RESERVED = RUST_KEYWORDS | {"pyrt", "dispatch"}

BUILTIN_FUNCS = {
    "abs", "all", "any", "ascii", "bin", "bool", "bytearray", "bytes",
    "callable", "chr", "dict", "divmod", "enumerate", "filter", "float",
    "format", "frozenset", "getattr", "hasattr", "hash", "hex", "id", "int",
    "isinstance", "issubclass", "iter", "len", "list", "map", "max", "min",
    "next", "oct", "open", "ord", "pow", "print", "range", "repr", "reversed",
    "round", "set", "setattr", "slice", "sorted", "str", "sum", "tuple",
    "type", "zip", "super", "object",
}
BUILTIN_TYPES = {
    "int", "float", "str", "bool", "list", "dict", "tuple", "set",
    "frozenset", "bytes", "bytearray", "object", "type", "complex",
}
BUILTIN_CONSTANTS = {
    "None": "Value::None",
    "True": "Value::Bool(true)",
    "False": "Value::Bool(false)",
    "Ellipsis": 'Value::Str(String::from("..."))',
}


class ConvertError(Exception):
    pass


@dataclass
class Issue:
    code: str
    message: str
    line: int = 0
    column: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "line": self.line,
            "column": self.column,
        }


@dataclass
class Symbol:
    kind: str  # function, class, global
    py_name: str
    rattle_name: str
    module: "ModuleInfo"
    node: Any = None
    info: Any = None
    value_node: Any = None


@dataclass
class Resolution:
    kind: str  # local_ref, local_module, ext_module, ext_path
    module: Optional["ModuleInfo"] = None
    symbol: Optional[Symbol] = None
    py_module: str = ""
    path: list[str] = field(default_factory=list)


@dataclass
class FunctionInfo:
    mod: "ModuleInfo"
    node: Any
    py_name: str
    rattle_name: str
    is_method: bool = False
    is_static: bool = False
    class_info: Optional["ClassInfo"] = None
    params: dict[str, Any] = field(default_factory=dict)
    assigned_names: set[str] = field(default_factory=set)
    local_names: set[str] = field(default_factory=set)


@dataclass
class ClassInfo:
    mod: "ModuleInfo"
    node: Any
    py_name: str
    rattle_name: str
    is_dataclass: bool = False
    bases_py: list[str] = field(default_factory=list)
    methods: list[FunctionInfo] = field(default_factory=list)
    fields: list[dict[str, Any]] = field(default_factory=list)
    has_init: bool = False


@dataclass
class ModuleInfo:
    python_name: str
    rel_posix: str
    rattle_path: str
    rattle_file: str
    is_package: bool
    is_root: bool
    synthetic_root: bool
    tree: ast.Module
    source: str
    symbols: dict[str, Symbol] = field(default_factory=dict)
    aliases: dict[str, Resolution] = field(default_factory=dict)
    children: list[str] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    functions: list[FunctionInfo] = field(default_factory=list)
    classes: list[ClassInfo] = field(default_factory=list)
    globals: list[Symbol] = field(default_factory=list)
    class_infos_by_name: dict[str, ClassInfo] = field(default_factory=dict)
    function_infos_by_name: dict[str, FunctionInfo] = field(default_factory=dict)

    def add_issue(self, code: str, message: str, node: Any = None, column: int | None = None) -> None:
        line = int(getattr(node, "lineno", 0) or 0)
        col = column if column is not None else int(getattr(node, "col_offset", 0) or 0)
        self.issues.append(Issue(code=code, message=message, line=line, column=col))


@dataclass
class GlobalDef:
    mod: ModuleInfo
    py_name: str
    rattle_name: str
    value_node: Any
    node: Any


def safe_ident(name: str, reserved: set[str] | None = None) -> str:
    reserved = reserved or RUST_KEYWORDS
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not cleaned:
        cleaned = "py"
    if cleaned[0].isdigit():
        cleaned = "_" + cleaned
    if cleaned in reserved:
        cleaned = cleaned + "_py"
    return cleaned


def local_ident(name: str) -> str:
    return safe_ident(name, LOCAL_RESERVED)


def top_ident(name: str) -> str:
    return safe_ident(name, TOP_RESERVED)


def module_segment(name: str) -> str:
    return safe_ident(name, MODULE_RESERVED)


def global_rattle_name(name: str) -> str:
    return "get_global_" + safe_ident(name, LOCAL_RESERVED)


def rust_str(text: str) -> str:
    out = ['"']
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 32 or code == 127:
            out.append("\\u{" + format(code, "x") + "}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def rust_string(text: str) -> str:
    return "String::from(" + rust_str(text) + ")"


def decorator_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = decorator_name(node.value)
        return (base + "." if base else "") + node.attr
    if isinstance(node, ast.Call):
        return decorator_name(node.func)
    return ""


def is_main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    test = node.test
    if len(test.ops) != 1 or len(test.comparators) != 1:
        return False
    if not isinstance(test.left, ast.Name) or test.left.id != "__name__":
        return False
    if not isinstance(test.ops[0], ast.Eq):
        return False
    right = test.comparators[0]
    return isinstance(right, ast.Constant) and right.value == "__main__"


def read_python_source(path: Path) -> str:
    try:
        with tokenize.open(path) as handle:
            return handle.read()
    except Exception:
        return path.read_text(encoding="utf-8", errors="replace")


def discover_modules(source: str) -> tuple[list[ModuleInfo], ModuleInfo, str, bool]:
    path = Path(source)
    package_name = ""
    root_dir: Optional[Path] = None
    single_file: Optional[Path] = None
    synthetic = False
    files: list[Path] = []

    if path.exists():
        if path.is_dir():
            root_dir = path.resolve()
            package_name = root_dir.name
            files = sorted(p for p in root_dir.rglob("*.py") if "__pycache__" not in p.parts)
            synthetic = not (root_dir / "__init__.py").is_file()
        elif path.name == "__init__.py":
            root_dir = path.resolve().parent
            package_name = root_dir.name
            files = sorted(p for p in root_dir.rglob("*.py") if "__pycache__" not in p.parts)
        else:
            single_file = path.resolve()
    else:
        try:
            spec = importlib.util.find_spec(source)
        except Exception as exc:
            raise ConvertError(f"cannot find Python source {source!r}: {exc}") from exc
        if spec is None:
            raise ConvertError(f"cannot find Python module or package {source!r}")
        if spec.submodule_search_locations:
            root_dir = Path(list(spec.submodule_search_locations)[0]).resolve()
            package_name = source
            files = sorted(p for p in root_dir.rglob("*.py") if "__pycache__" not in p.parts)
            synthetic = not (root_dir / "__init__.py").is_file()
        elif spec.origin and spec.origin not in ("built-in", "frozen"):
            single_file = Path(spec.origin).resolve()
        else:
            raise ConvertError(f"Python module {source!r} has no source file")

    modules: list[ModuleInfo] = []
    root_kind_is_binary = False

    if single_file is not None:
        source_text = read_python_source(single_file)
        try:
            tree = ast.parse(source_text, filename=str(single_file))
        except SyntaxError as exc:
            raise ConvertError(f"syntax error in {single_file}: {exc}") from exc
        python_name = single_file.stem
        root_kind_is_binary = True
        root = ModuleInfo(
            python_name=python_name,
            rel_posix=single_file.name,
            rattle_path="crate",
            rattle_file="src/main.rs",
            is_package=False,
            is_root=True,
            synthetic_root=False,
            tree=tree,
            source=source_text,
        )
        modules.append(root)
        crate_default = safe_ident(python_name, RUST_KEYWORDS)
        return modules, root, crate_default, root_kind_is_binary

    assert root_dir is not None
    root_kind_is_binary = False

    # First pass: create all modules.
    by_rel: dict[str, ModuleInfo] = {}
    for file_path in files:
        if "__pycache__" in file_path.parts:
            continue
        rel = file_path.relative_to(root_dir).as_posix()
        parts = Path(rel).with_suffix("").parts
        is_init = bool(parts) and parts[-1] == "__init__"
        if is_init and len(parts) == 1:
            python_name = package_name
            rattle_path = "crate"
            rattle_file = "src/lib.rs"
            is_root = True
            is_package = True
            rel_posix = "__init__.py"
        elif is_init:
            pkg_parts = list(parts[:-1])
            python_name = ".".join([package_name] + pkg_parts)
            rattle_parts = [module_segment(part) for part in pkg_parts]
            rattle_path = "crate::" + "::".join(rattle_parts)
            rattle_file = "src/" + "/".join(rattle_parts) + "/mod.rs"
            is_root = False
            is_package = True
            rel_posix = rel
        else:
            file_parts = list(parts)
            python_name = ".".join([package_name] + file_parts)
            rattle_parts = [module_segment(part) for part in file_parts]
            rattle_path = "crate::" + "::".join(rattle_parts)
            rattle_file = "src/" + "/".join(rattle_parts) + ".rs"
            is_root = False
            is_package = False
            rel_posix = rel
        source_text = read_python_source(file_path)
        try:
            tree = ast.parse(source_text, filename=str(file_path))
        except SyntaxError as exc:
            raise ConvertError(f"syntax error in {file_path}: {exc}") from exc
        mod = ModuleInfo(
            python_name=python_name,
            rel_posix=rel_posix,
            rattle_path=rattle_path,
            rattle_file=rattle_file,
            is_package=is_package,
            is_root=is_root,
            synthetic_root=False,
            tree=tree,
            source=source_text,
        )
        modules.append(mod)
        by_rel[rel] = mod

    root = next((mod for mod in modules if mod.is_root), None)
    if root is None:
        root = ModuleInfo(
            python_name=package_name,
            rel_posix="__init__.py",
            rattle_path="crate",
            rattle_file="src/lib.rs",
            is_package=True,
            is_root=True,
            synthetic_root=True,
            tree=ast.Module(body=[], type_ignores=[]),
            source="",
        )
        modules.insert(0, root)

    # Attach child module declarations.
    by_rattle_path = {mod.rattle_path: mod for mod in modules}
    for mod in modules:
        if mod.is_root:
            continue
        parent_path, segment = mod.rattle_path.rsplit("::", 1)
        parent = by_rattle_path.get(parent_path)
        if parent is None:
            raise ConvertError(f"cannot find parent module for {mod.python_name}")
        parent.children.append(segment)

    crate_default = safe_ident(package_name, RUST_KEYWORDS)
    modules.sort(key=lambda m: (0 if m.is_root else 1, m.rattle_file))
    return modules, root, crate_default, root_kind_is_binary


def build_params(func_node: ast.FunctionDef | ast.AsyncFunctionDef, skip_first: bool) -> dict[str, Any]:
    args = func_node.args
    pos_args = list(args.posonlyargs) + list(args.args)
    self_name = None
    if skip_first and pos_args:
        self_name = pos_args[0].arg
        pos_args = pos_args[1:]
    total_pos_before = len(args.posonlyargs) + len(args.args)
    first_default = total_pos_before - len(args.defaults)
    original_pos = list(args.posonlyargs) + list(args.args)
    start_index = 1 if (skip_first and original_pos) else 0
    defaults: dict[str, Any] = {}
    pos_names: list[str] = []
    for offset, arg in enumerate(pos_args):
        original_index = offset + start_index
        pos_names.append(arg.arg)
        default_node = None
        if original_index >= first_default and args.defaults:
            default_node = args.defaults[original_index - first_default]
        defaults[arg.arg] = default_node
    kwonly_names: list[str] = []
    for idx, arg in enumerate(args.kwonlyargs):
        kwonly_names.append(arg.arg)
        defaults[arg.arg] = args.kw_defaults[idx] if idx < len(args.kw_defaults) else None
    vararg = args.vararg.arg if args.vararg is not None else None
    kwarg = args.kwarg.arg if args.kwarg is not None else None
    return {
        "self_name": self_name,
        "pos_names": pos_names,
        "kwonly_names": kwonly_names,
        "names": pos_names + kwonly_names,
        "pos_count": len(pos_names),
        "vararg": vararg,
        "kwarg": kwarg,
        "defaults": defaults,
    }


def collect_target_names(target: ast.AST, names: set[str]) -> None:
    if isinstance(target, ast.Name):
        names.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            collect_target_names(elt, names)
    elif isinstance(target, ast.Starred):
        collect_target_names(target.value, names)


def collect_local_names_statements(statements: list[ast.stmt]) -> set[str]:
    names: set[str] = set()

    def visit_expr(node: ast.AST) -> None:
        if isinstance(node, ast.Lambda):
            return
        if isinstance(node, ast.NamedExpr):
            collect_target_names(node.target, names)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for generator in node.generators:
                collect_target_names(generator.target, names)
                visit_expr(generator.iter)
                for cond in generator.ifs:
                    visit_expr(cond)
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
                visit_expr(node.elt)
            else:
                visit_expr(node.key)
                visit_expr(node.value)
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                visit_expr(child)

    def visit_stmt(stmt: ast.stmt) -> None:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(stmt.name)
            return
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                collect_target_names(target, names)
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            collect_target_names(stmt.target, names)
        elif isinstance(stmt, ast.For):
            collect_target_names(stmt.target, names)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                if item.optional_vars is not None:
                    collect_target_names(item.optional_vars, names)
        elif isinstance(stmt, ast.Try):
            for handler in stmt.handlers:
                if handler.name:
                    names.add(handler.name)
        for child in ast.iter_child_nodes(stmt):
            if isinstance(child, ast.stmt):
                visit_stmt(child)
            elif isinstance(child, ast.expr):
                visit_expr(child)

    for statement in statements:
        visit_stmt(statement)
    return names


def prescan_module(mod: ModuleInfo) -> None:
    for node in mod.tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if isinstance(node, ast.AsyncFunctionDef):
                mod.add_issue("async-generated-sync", "async function is generated as synchronous", node)
            rattle_name = top_ident(node.name)
            skip_first = False
            params = build_params(node, skip_first)
            info = FunctionInfo(
                mod=mod,
                node=node,
                py_name=node.name,
                rattle_name=rattle_name,
                params=params,
            )
            if any(decorator_name(d) != "" for d in node.decorator_list):
                for dec in node.decorator_list:
                    name = decorator_name(dec)
                    if name not in ("staticmethod",):
                        mod.add_issue("decorator-ignored", f"decorator @{name} is ignored", dec)
            mod.functions.append(info)
            mod.function_infos_by_name[node.name] = info
            mod.symbols[node.name] = Symbol(
                kind="function",
                py_name=node.name,
                rattle_name=rattle_name,
                module=mod,
                node=node,
                info=info,
            )
        elif isinstance(node, ast.ClassDef):
            cls_rattle = top_ident(node.name)
            decorators = [decorator_name(d) for d in node.decorator_list]
            is_dc = any(name in ("dataclass", "dataclasses.dataclass") for name in decorators)
            for dec, dec_name in zip(node.decorator_list, decorators):
                if dec_name not in ("dataclass", "dataclasses.dataclass"):
                    mod.add_issue("decorator-ignored", f"decorator @{dec_name} is ignored", dec)
            bases: list[str] = []
            for base in node.bases:
                if isinstance(base, ast.Name):
                    bases.append(base.id)
                else:
                    mod.add_issue("base-expression-ignored", "complex base class expression is ignored", base)
            cls = ClassInfo(
                mod=mod,
                node=node,
                py_name=node.name,
                rattle_name=cls_rattle,
                is_dataclass=is_dc,
                bases_py=bases,
            )
            mod.classes.append(cls)
            mod.class_infos_by_name[node.name] = cls
            mod.symbols[node.name] = Symbol(
                kind="class",
                py_name=node.name,
                rattle_name=cls_rattle,
                module=mod,
                node=node,
                info=cls,
            )
            for stmt in node.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if isinstance(stmt, ast.AsyncFunctionDef):
                        mod.add_issue("async-generated-sync", "async method is generated as synchronous", stmt)
                    method_decorators = [decorator_name(d) for d in stmt.decorator_list]
                    is_static = "staticmethod" in method_decorators
                    if "classmethod" in method_decorators:
                        mod.add_issue("classmethod-unsupported", "classmethod is generated as an instance method", stmt)
                    if "property" in method_decorators:
                        mod.add_issue("property-unsupported", "property getter is not called on attribute access", stmt)
                    for dec, dec_name in zip(stmt.decorator_list, method_decorators):
                        if dec_name not in ("staticmethod", "classmethod", "property", "abstractmethod"):
                            mod.add_issue("decorator-ignored", f"decorator @{dec_name} is ignored", dec)
                    skip_first = not is_static
                    params = build_params(stmt, skip_first)
                    method_rattle = "m_" + local_ident(stmt.name)
                    info = FunctionInfo(
                        mod=mod,
                        node=stmt,
                        py_name=stmt.name,
                        rattle_name=cls_rattle + "__" + method_rattle,
                        is_method=True,
                        is_static=is_static,
                        class_info=cls,
                        params=params,
                    )
                    if not is_static and params["self_name"] is None:
                        mod.add_issue("method-without-self", "method has no self parameter", stmt)
                    cls.methods.append(info)
                    if stmt.name == "__init__":
                        cls.has_init = True
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    cls.fields.append({
                        "name": stmt.target.id,
                        "value": stmt.value,
                        "has_value": stmt.value is not None,
                        "annotated": True,
                    })
                elif isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name):
                            cls.fields.append({
                                "name": target.id,
                                "value": stmt.value,
                                "has_value": True,
                                "annotated": False,
                            })
                        else:
                            mod.add_issue("class-assignment-skipped", "complex class assignment is skipped", stmt)
                elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                    continue
                elif isinstance(stmt, ast.Pass):
                    continue
                else:
                    mod.add_issue("class-statement-skipped", "class body statement is skipped", stmt)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    sym = Symbol(
                        kind="global",
                        py_name=target.id,
                        rattle_name=global_rattle_name(target.id),
                        module=mod,
                        node=node,
                        value_node=node.value,
                    )
                    mod.symbols[target.id] = sym
                    mod.globals.append(sym)
                else:
                    mod.add_issue("top-level-target-skipped", "top-level complex assignment target is skipped", node)
            if len(node.targets) > 1:
                mod.add_issue("top-level-multiple-targets", "top-level multiple assignment evaluates the value more than once", node)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name):
                if node.value is not None:
                    sym = Symbol(
                        kind="global",
                        py_name=node.target.id,
                        rattle_name=global_rattle_name(node.target.id),
                        module=mod,
                        node=node,
                        value_node=node.value,
                    )
                    mod.symbols[node.target.id] = sym
                    mod.globals.append(sym)
                else:
                    mod.add_issue("annotated-global-skipped", "annotated global without a value has no runtime getter", node)
            else:
                mod.add_issue("top-level-target-skipped", "top-level annotated target is skipped", node)
        elif isinstance(node, ast.Import) or isinstance(node, ast.ImportFrom):
            continue
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue
        elif isinstance(node, ast.Pass):
            continue


def collect_import_nodes(tree: ast.Module) -> list[ast.AST]:
    imports: list[ast.AST] = []

    def visit(stmts: list[ast.stmt]) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                imports.append(stmt)
            elif isinstance(stmt, (ast.If, ast.For, ast.While, ast.With, ast.AsyncWith, ast.Try)):
                for child in ast.iter_child_nodes(stmt):
                    if isinstance(child, ast.stmt):
                        visit([child])
                    elif isinstance(child, ast.ExceptHandler):
                        visit(child.body)
            elif isinstance(child_stmt := stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visit(child_stmt.body)

    visit(tree.body)
    return imports


def current_package_parts(mod: ModuleInfo) -> list[str]:
    parts = mod.python_name.split(".")
    if mod.is_package:
        return parts
    return parts[:-1]


def resolve_module_attr(target: ModuleInfo, attr: str, modules_by_name: dict[str, ModuleInfo]) -> Optional[Resolution]:
    if attr in target.symbols:
        return Resolution(kind="local_ref", module=target, symbol=target.symbols[attr])
    if attr in target.aliases:
        return target.aliases[attr]
    full = target.python_name + "." + attr
    if full in modules_by_name:
        return Resolution(kind="local_module", module=modules_by_name[full])
    return None


def process_imports(modules: list[ModuleInfo], modules_by_name: dict[str, ModuleInfo]) -> None:
    pending_wildcards: list[tuple[ModuleInfo, ModuleInfo, ast.AST]] = []

    for mod in modules:
        for node in collect_import_nodes(mod.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    full = alias.name
                    bind_name = alias.asname or full.split(".")[0]
                    if bind_name in mod.symbols:
                        # A local definition wins over an import with the same name.
                        continue
                    if alias.asname:
                        if full in modules_by_name:
                            mod.aliases[alias.asname] = Resolution(kind="local_module", module=modules_by_name[full])
                        else:
                            mod.aliases[alias.asname] = Resolution(kind="ext_module", py_module=full)
                    else:
                        top = full.split(".")[0]
                        if top in modules_by_name:
                            mod.aliases[top] = Resolution(kind="local_module", module=modules_by_name[top])
                        else:
                            mod.aliases[top] = Resolution(kind="ext_module", py_module=top)
            elif isinstance(node, ast.ImportFrom):
                if node.module == "__future__":
                    continue
                if node.level and node.level > 0:
                    base_parts = current_package_parts(mod)
                    if node.level - 1 > len(base_parts):
                        mod.add_issue("bad-relative-import", "relative import goes above the package root", node)
                        continue
                    keep = len(base_parts) - (node.level - 1)
                    target_parts = base_parts[:keep]
                    if node.module:
                        target_parts = target_parts + node.module.split(".")
                    target_prefix = ".".join(target_parts)
                else:
                    target_prefix = node.module or ""
                target_mod = modules_by_name.get(target_prefix) if target_prefix else None
                if target_mod is not None:
                    for alias in node.names:
                        if alias.name == "*":
                            pending_wildcards.append((mod, target_mod, node))
                            continue
                        bind_name = alias.asname or alias.name
                        res = resolve_module_attr(target_mod, alias.name, modules_by_name)
                        if res is not None:
                            if bind_name not in mod.symbols:
                                mod.aliases[bind_name] = res
                        else:
                            mod.add_issue(
                                "unresolved-import",
                                f"cannot resolve {alias.name!r} in {target_prefix!r}",
                                node,
                            )
                elif target_prefix:
                    for alias in node.names:
                        if alias.name == "*":
                            mod.add_issue("external-wildcard-import", "external wildcard import is not expanded", node)
                            continue
                        bind_name = alias.asname or alias.name
                        if bind_name in mod.symbols:
                            continue
                        mod.aliases[bind_name] = Resolution(
                            kind="ext_path",
                            py_module=target_prefix,
                            path=[alias.name],
                        )
                else:
                    mod.add_issue("bad-import", "import has no module target", node)

    # Resolve local wildcard imports in a few passes to handle re-exports.
    for _ in range(4):
        changed = False
        for importer, target, node in pending_wildcards:
            if target is importer:
                continue
            names: dict[str, Resolution] = {}
            for sym_name, sym in target.symbols.items():
                if not sym_name.startswith("_"):
                    names[sym_name] = Resolution(kind="local_ref", module=target, symbol=sym)
            for alias_name, alias_res in target.aliases.items():
                if not alias_name.startswith("_"):
                    names[alias_name] = alias_res
            for child in target.children:
                for candidate in modules_by_name.values():
                    if candidate.rattle_path == target.rattle_path + "::" + child and not child.startswith("_"):
                        names[child] = Resolution(kind="local_module", module=candidate)
            for name, res in names.items():
                if name not in importer.symbols and name not in importer.aliases:
                    importer.aliases[name] = res
                    changed = True
        if not changed:
            break


class CodeGen:
    def __init__(
        self,
        project: "Project",
        mod: ModuleInfo,
        local_names: set[str] | None = None,
        self_name: str | None = None,
        class_info: ClassInfo | None = None,
        main_name: str | None = None,
    ) -> None:
        self.project = project
        self.mod = mod
        self.local_names = set(local_names or set())
        self.self_name = self_name
        self.class_info = class_info
        self.main_name = main_name
        self.counter = 0

    def fresh(self, prefix: str = "tmp") -> str:
        self.counter += 1
        return f"__{prefix}{self.counter}"

    def path(self, module: ModuleInfo, name: str) -> str:
        return module.rattle_path + "::" + name

    def add_issue(self, code: str, message: str, node: Any = None) -> None:
        self.mod.add_issue(code, message, node)

    # ------------------------------------------------------------------
    # Symbol and name helpers
    # ------------------------------------------------------------------
    def symbol_value(self, symbol: Symbol, node: Any = None) -> str:
        if symbol.kind == "class":
            return f'Value::Type(String::from("{symbol.py_name}"))'
        if symbol.kind == "global":
            return self.path(symbol.module, symbol.rattle_name) + "()"
        if symbol.kind == "function":
            if node is not None:
                self.add_issue(
                    "first-class-function",
                    f"function {symbol.py_name!r} is used as a value",
                    node,
                )
            return f'pyrt::fail("function {symbol.py_name} is used as a value")'
        return 'pyrt::fail("unsupported symbol value")'

    def resolution_value(self, res: Resolution, node: Any = None) -> str:
        if res.kind == "local_ref" and res.symbol is not None:
            return self.symbol_value(res.symbol, node)
        if res.kind == "local_module":
            name = res.module.python_name if res.module else "module"
            return f'pyrt::fail("module {name} is used as a value")'
        if res.kind == "ext_module":
            return f'pyrt::fail("module {res.py_module} is used as a value")'
        if res.kind == "ext_path":
            if len(res.path) == 1:
                module_name = res.py_module
                attr_name = res.path[0]
            else:
                module_name = res.py_module + "." + ".".join(res.path[:-1])
                attr_name = res.path[-1]
            return f"pyrt::rpc_attr({rust_str(module_name)}, {rust_str(attr_name)})"
        return 'pyrt::fail("unknown value")'

    def resolve_base_name(self, name: str) -> Optional[Resolution]:
        if name in self.mod.symbols:
            return Resolution(kind="local_ref", module=self.mod, symbol=self.mod.symbols[name])
        if name in self.mod.aliases:
            return self.mod.aliases[name]
        return None

    def resolve_chain_names(self, names: list[str]) -> Optional[Resolution]:
        if not names:
            return None
        base = names[0]
        res = self.resolve_base_name(base)
        if res is None:
            return None
        for attr in names[1:]:
            if res.kind == "local_module" and res.module is not None:
                next_res = resolve_module_attr(res.module, attr, self.project.modules_by_name)
                if next_res is None:
                    return None
                res = next_res
            elif res.kind == "ext_path":
                res = Resolution(kind="ext_path", py_module=res.py_module, path=res.path + [attr])
            elif res.kind == "ext_module":
                res = Resolution(kind="ext_path", py_module=res.py_module, path=[attr])
            else:
                return None
        return res

    def flatten_attribute(self, node: ast.AST) -> Optional[tuple[list[str], ast.AST]]:
        attrs: list[str] = []
        current: ast.AST = node
        while isinstance(current, ast.Attribute):
            attrs.append(current.attr)
            current = current.value
        if not isinstance(current, ast.Name):
            return None
        attrs.reverse()
        return [current.id] + attrs, current

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------
    def expr(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return self.expr_name(node)
        if isinstance(node, ast.Constant):
            return self.expr_constant(node)
        if isinstance(node, ast.JoinedStr):
            parts = []
            for value in node.values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    parts.append(f"Value::Str({rust_string(value.value)})")
                elif isinstance(value, ast.FormattedValue):
                    if value.conversion != -1 or value.format_spec is not None:
                        self.add_issue("fstring-format-partial", "f-string conversion/format spec is ignored", value)
                    parts.append(self.expr(value.value))
                else:
                    parts.append(self.expr(value))
            if not parts:
                return 'Value::Str(String::from(""))'
            return "pyrt::format_parts(vec![" + ", ".join(parts) + "])"
        if isinstance(node, ast.FormattedValue):
            return self.expr(node.value)
        if isinstance(node, ast.List):
            return self.expr_sequence_literal(node.elts, "new_list", node)
        if isinstance(node, ast.Tuple):
            return self.expr_sequence_literal(node.elts, "new_tuple", node)
        if isinstance(node, ast.Set):
            return self.expr_sequence_literal(node.elts, "new_set", node)
        if isinstance(node, ast.Dict):
            return self.expr_dict(node)
        if isinstance(node, ast.ListComp):
            return self.expr_comprehension(node, "list", node.elt)
        if isinstance(node, ast.SetComp):
            return self.expr_comprehension(node, "set", node.elt)
        if isinstance(node, ast.DictComp):
            return self.expr_comprehension(node, "dict", (node.key, node.value))
        if isinstance(node, ast.GeneratorExp):
            self.add_issue("generator-made-eager", "generator expression is evaluated eagerly as a list", node)
            return self.expr_comprehension(node, "generator", node.elt)
        if isinstance(node, ast.BinOp):
            return self.expr_binop(node)
        if isinstance(node, ast.UnaryOp):
            return self.expr_unaryop(node)
        if isinstance(node, ast.BoolOp):
            return self.expr_boolop(node)
        if isinstance(node, ast.Compare):
            return self.expr_compare(node)
        if isinstance(node, ast.IfExp):
            test = self.expr(node.test)
            body = self.expr(node.body)
            orelse = self.expr(node.orelse)
            return f"{{ if pyrt::truthy(&({test})) {{ {body} }} else {{ {orelse} }} }}"
        if isinstance(node, ast.Call):
            return self.expr_call(node)
        if isinstance(node, ast.Attribute):
            return self.expr_attribute(node)
        if isinstance(node, ast.Subscript):
            return self.expr_subscript(node)
        if isinstance(node, ast.Slice):
            return 'pyrt::fail("bare slice is not a value")'
        if isinstance(node, ast.NamedExpr):
            if isinstance(node.target, ast.Name) and node.target.id in self.local_names:
                ident = local_ident(node.target.id)
                value = self.expr(node.value)
                return f"{{ {ident} = ({value}); {ident}.clone() }}"
            self.add_issue("named-expression-unsupported", "named expression outside a known local is unsupported", node)
            return 'pyrt::fail("named expression target is unsupported")'
        if isinstance(node, ast.Lambda):
            self.add_issue("lambda-unsupported", "lambda expression is unsupported", node)
            return 'pyrt::fail("lambda is unsupported by pyrattle")'
        if isinstance(node, ast.Await):
            self.add_issue("await-dropped", "await is dropped and the call runs synchronously", node)
            return self.expr(node.value)
        if isinstance(node, (ast.Yield, ast.YieldFrom)):
            self.add_issue("yield-unsupported", "generator yield is unsupported", node)
            return 'pyrt::fail("yield is unsupported by pyrattle")'
        if isinstance(node, ast.Starred):
            return self.expr(node.value)
        self.add_issue("expression-unsupported", f"expression {type(node).__name__} is unsupported", node)
        return f'pyrt::fail("unsupported expression {type(node).__name__}")'

    def expr_name(self, node: ast.Name) -> str:
        name = node.id
        if name in BUILTIN_CONSTANTS:
            return BUILTIN_CONSTANTS[name]
        if name == "__name__":
            if self.main_name is not None:
                return f"Value::Str({rust_string(self.main_name)})"
            return f"Value::Str({rust_string(self.mod.python_name)})"
        if name == "__doc__":
            return "Value::None"
        if name == "__file__":
            return f"Value::Str({rust_string(self.mod.rel_posix)})"
        if self.self_name is not None and name == self.self_name:
            return "self_.clone()"
        if name in self.local_names:
            return local_ident(name) + ".clone()"
        sym = self.mod.symbols.get(name)
        if sym is not None:
            return self.symbol_value(sym, node)
        if name in self.mod.aliases:
            return self.resolution_value(self.mod.aliases[name], node)
        if name in BUILTIN_TYPES:
            return f'Value::Type(String::from("{name}"))'
        if name in BUILTIN_FUNCS:
            self.add_issue("first-class-builtin", f"builtin {name!r} is used as a value", node)
            return f'pyrt::fail("builtin {name} is used as a value")'
        self.add_issue("unresolved-name", f"name {name!r} is not resolved at conversion time", node)
        return f'pyrt::fail("unresolved name {name}")'

    def expr_constant(self, node: ast.Constant) -> str:
        value = node.value
        if value is None:
            return "Value::None"
        if isinstance(value, bool):
            return "Value::Bool(true)" if value else "Value::Bool(false)"
        if isinstance(value, int):
            if -(2 ** 63) <= value <= 2 ** 63 - 1:
                return f"Value::Int({value})"
            self.add_issue("big-int-precision", "integer is too large for i64 and is converted to float", node)
            return f"Value::Float({float(value)!r})"
        if isinstance(value, float):
            if value != value or value in (float("inf"), float("-inf")):
                self.add_issue("non-finite-float", "non-finite float literal is not supported", node)
                return "Value::None"
            text = repr(value)
            return f"Value::Float({text})"
        if isinstance(value, str):
            return f"Value::Str({rust_string(value)})"
        if isinstance(value, bytes):
            items = ", ".join(str(b) for b in value)
            return f"Value::Bytes(vec![{items}])"
        if value is Ellipsis:
            return 'Value::Str(String::from("..."))'
        if isinstance(value, complex):
            self.add_issue("complex-unsupported", "complex number literal is unsupported", node)
            return 'pyrt::fail("complex numbers are unsupported")'
        self.add_issue("constant-unsupported", f"constant {type(value).__name__} is unsupported", node)
        return 'pyrt::fail("unsupported constant")'

    def expr_sequence_literal(self, elts: list[ast.expr], constructor: str, node: Any) -> str:
        if any(isinstance(elt, ast.Starred) for elt in elts):
            temp = self.fresh("seq")
            lines = [f"let mut {temp}: Vec<Value> = Vec::new();"]
            for elt in elts:
                if isinstance(elt, ast.Starred):
                    lines.append(f"pyrt::extend_values(&mut {temp}, {self.expr(elt.value)});")
                else:
                    lines.append(f"{temp}.push({self.expr(elt)});")
            lines.append(f"pyrt::{constructor}({temp})")
            return "{ " + " ".join(lines) + " }"
        if not elts:
            return f"pyrt::{constructor}(Vec::new())"
        return f"pyrt::{constructor}(vec![" + ", ".join(self.expr(elt) for elt in elts) + "])"

    def expr_dict(self, node: ast.Dict) -> str:
        if any(key is None for key in node.keys):
            self.add_issue("dict-unpack-unsupported", "dictionary unpacking in a literal is unsupported", node)
            return 'pyrt::fail("dictionary unpacking is unsupported by pyrattle")'
        pairs = []
        for key, value in zip(node.keys, node.values):
            assert key is not None
            pairs.append(f"({self.expr(key)}, {self.expr(value)})")
        if not pairs:
            return "pyrt::new_dict(Vec::new())"
        return "pyrt::new_dict(vec![" + ", ".join(pairs) + "])"

    def expr_comprehension(self, node: ast.AST, kind: str, element: Any) -> str:
        temp = self.fresh("comp")
        lines: list[str] = []
        target_names: set[str] = set()
        generators = node.generators  # type: ignore[attr-defined]
        for generator in generators:
            collect_target_names(generator.target, target_names)
        for name in sorted(target_names):
            lines.append(f"let mut {local_ident(name)} = Value::None;")
        if kind == "dict":
            lines.append(f"let mut {temp}: Vec<(Value, Value)> = Vec::new();")
        else:
            lines.append(f"let mut {temp}: Vec<Value> = Vec::new();")
        comp_gen = self.with_extra_locals(target_names)

        def emit_push(indent: str) -> None:
            if kind == "dict":
                key_node, value_node = element
                lines.append(
                    f"{indent}{temp}.push(({comp_gen.expr(key_node)}, {comp_gen.expr(value_node)}));"
                )
            else:
                lines.append(f"{indent}{temp}.push({comp_gen.expr(element)});")

        def emit_loop(index: int, indent: str) -> None:
            if index >= len(generators):
                emit_push(indent)
                return
            generator = generators[index]
            iter_temp = comp_gen.fresh("iter")
            idx_temp = comp_gen.fresh("idx")
            item_temp = comp_gen.fresh("item")
            iter_gen = self if index == 0 else comp_gen
            lines.append(
                f"{indent}let mut {iter_temp} = pyrt::iter_value(&({iter_gen.expr(generator.iter)}));"
            )
            lines.append(f"{indent}let mut {idx_temp} = 0;")
            lines.append(f"{indent}while {idx_temp} < {iter_temp}.len() {{")
            inner = indent + "    "
            lines.append(f"{inner}let {item_temp} = {iter_temp}[{idx_temp}].clone();")
            lines.append(f"{inner}{idx_temp} += 1;")
            comp_gen.emit_assignment_statements(generator.target, f"{item_temp}.clone()", len(inner), lines)
            if generator.ifs:
                emit_conditions(index, 0, inner)
            else:
                emit_loop(index + 1, inner)
            lines.append(f"{indent}}}")

        def emit_conditions(index: int, cond_index: int, indent: str) -> None:
            generator = generators[index]
            if cond_index >= len(generator.ifs):
                emit_loop(index + 1, indent)
                return
            cond = comp_gen.expr(generator.ifs[cond_index])
            lines.append(f"{indent}if pyrt::truthy(&({cond})) {{")
            emit_conditions(index, cond_index + 1, indent + "    ")
            lines.append(f"{indent}}}")

        emit_loop(0, "")
        self.counter = max(self.counter, comp_gen.counter)
        if kind == "dict":
            lines.append(f"pyrt::new_dict({temp})")
        elif kind == "set":
            lines.append(f"pyrt::new_set({temp})")
        else:
            lines.append(f"pyrt::new_list({temp})")
        return "{ " + " ".join(lines) + " }"

    def with_extra_locals(self, names: set[str]) -> "CodeGen":
        clone = CodeGen(
            self.project,
            self.mod,
            local_names=self.local_names | names,
            self_name=self.self_name,
            class_info=self.class_info,
            main_name=self.main_name,
        )
        clone.counter = self.counter
        return clone

    def expr_binop(self, node: ast.BinOp) -> str:
        left = self.expr(node.left)
        right = self.expr(node.right)
        mapping = {
            ast.Add: "add",
            ast.Sub: "sub",
            ast.Mult: "mul",
            ast.Div: "true_div",
            ast.FloorDiv: "floor_div",
            ast.Mod: "modulo",
            ast.Pow: "power",
            ast.BitAnd: "bit_and",
            ast.BitOr: "bit_or",
            ast.BitXor: "bit_xor",
            ast.LShift: "lshift",
            ast.RShift: "rshift",
        }
        func = mapping.get(type(node.op))
        if func is None:
            self.add_issue("operator-unsupported", f"operator {type(node.op).__name__} is unsupported", node)
            return 'pyrt::fail("unsupported binary operator")'
        return f"pyrt::{func}(({left}), ({right}))"

    def expr_unaryop(self, node: ast.UnaryOp) -> str:
        operand = self.expr(node.operand)
        if isinstance(node.op, ast.Not):
            return f"Value::Bool(!pyrt::truthy(&({operand})))"
        if isinstance(node.op, ast.USub):
            return f"pyrt::neg({operand})"
        if isinstance(node.op, ast.UAdd):
            return f"pyrt::pos({operand})"
        if isinstance(node.op, ast.Invert):
            return f"pyrt::invert({operand})"
        self.add_issue("operator-unsupported", "unary operator is unsupported", node)
        return 'pyrt::fail("unsupported unary operator")'

    def expr_boolop(self, node: ast.BoolOp) -> str:
        is_and = isinstance(node.op, ast.And)

        def build(index: int) -> str:
            if index >= len(node.values) - 1:
                return self.expr(node.values[index])
            temp = self.fresh("logic")
            left = self.expr(node.values[index])
            right = build(index + 1)
            if is_and:
                return f"{{ let mut {temp} = {left}; if pyrt::truthy(&{temp}) {{ {right} }} else {{ {temp} }} }}"
            return f"{{ let mut {temp} = {left}; if pyrt::truthy(&{temp}) {{ {temp} }} else {{ {right} }} }}"

        return build(0)

    def compare_call(self, op: ast.cmpop, left: str, right: str) -> str:
        if isinstance(op, ast.Eq):
            return f"pyrt::eq(&{left}, &{right})"
        if isinstance(op, ast.NotEq):
            return f"!pyrt::eq(&{left}, &{right})"
        if isinstance(op, ast.Lt):
            return f"pyrt::lt(&{left}, &{right})"
        if isinstance(op, ast.LtE):
            return f"pyrt::le(&{left}, &{right})"
        if isinstance(op, ast.Gt):
            return f"pyrt::gt(&{left}, &{right})"
        if isinstance(op, ast.GtE):
            return f"pyrt::ge(&{left}, &{right})"
        if isinstance(op, ast.Is):
            return f"pyrt::is_value(&{left}, &{right})"
        if isinstance(op, ast.IsNot):
            return f"!pyrt::is_value(&{left}, &{right})"
        if isinstance(op, ast.In):
            return f"pyrt::contains_value(&{right}, &{left})"
        if isinstance(op, ast.NotIn):
            return f"!pyrt::contains_value(&{right}, &{left})"
        self.add_issue("comparison-unsupported", "comparison operator is unsupported", None)
        return "false"

    def expr_compare(self, node: ast.Compare) -> str:
        left_temp = self.fresh("cmp")
        lines = [f"let mut {left_temp} = {self.expr(node.left)};"]

        def emit_at(index: int, left_ref: str, indent: str) -> None:
            right_temp = self.fresh("cmp")
            right_expr = self.expr(node.comparators[index])
            lines.append(f"{indent}let mut {right_temp} = {right_expr};")
            cond = self.compare_call(node.ops[index], left_ref, right_temp)
            if index == len(node.ops) - 1:
                lines.append(f"{indent}Value::Bool({cond})")
            else:
                lines.append(f"{indent}if {cond} {{")
                emit_at(index + 1, right_temp, indent + "    ")
                lines.append(f"{indent}}} else {{")
                lines.append(f"{indent}    Value::Bool(false)")
                lines.append(f"{indent}}}")

        emit_at(0, left_temp, "")
        return "{ " + " ".join(lines) + " }"

    def expr_attribute(self, node: ast.Attribute) -> str:
        flattened = self.flatten_attribute(node)
        if flattened is not None:
            names, root = flattened
            root_is_local = isinstance(root, ast.Name) and (
                root.id in self.local_names or (self.self_name is not None and root.id == self.self_name)
            )
            if not root_is_local:
                res = self.resolve_chain_names(names)
                if res is not None:
                    return self.resolution_value(res, node)
        base = self.expr(node.value)
        if isinstance(node.value, ast.Name) and (
            node.value.id in self.local_names or (self.self_name is not None and node.value.id == self.self_name)
        ):
            if self.self_name is not None and node.value.id == self.self_name:
                return f"pyrt::getattr(&self_.clone(), {rust_str(node.attr)})"
            return f"pyrt::getattr(&{local_ident(node.value.id)}, {rust_str(node.attr)})"
        temp = self.fresh("recv")
        return f"{{ let {temp} = {base}; pyrt::getattr(&{temp}, {rust_str(node.attr)}) }}"

    def slice_expr(self, node: ast.Subscript) -> str:
        slice_node = node.slice
        container = self.expr(node.value)
        if isinstance(slice_node, ast.Slice):
            start = self.expr(slice_node.lower) if slice_node.lower is not None else "Value::None"
            stop = self.expr(slice_node.upper) if slice_node.upper is not None else "Value::None"
            step = self.expr(slice_node.step) if slice_node.step is not None else "Value::None"
            cont_temp = self.fresh("cont")
            start_temp = self.fresh("start")
            stop_temp = self.fresh("stop")
            step_temp = self.fresh("step")
            return (
                f"{{ let {cont_temp} = {container}; let {start_temp} = {start}; "
                f"let {stop_temp} = {stop}; let {step_temp} = {step}; "
                f"pyrt::getslice(&{cont_temp}, &{start_temp}, &{stop_temp}, &{step_temp}) }}"
            )
        index = self.expr(slice_node)
        cont_temp = self.fresh("cont")
        idx_temp = self.fresh("idx")
        return f"{{ let {cont_temp} = {container}; let {idx_temp} = {index}; pyrt::getitem(&{cont_temp}, &{idx_temp}) }}"

    def expr_subscript(self, node: ast.Subscript) -> str:
        return self.slice_expr(node)

    def call_args_simple(self, node: ast.Call) -> tuple[str, str, bool]:
        args = "vec![" + ", ".join(self.expr(arg) for arg in node.args) + "]" if node.args else "Vec::new()"
        kw_parts = []
        for keyword in node.keywords:
            if keyword.arg is None:
                continue
            kw_parts.append(f"({rust_string(keyword.arg)}, {self.expr(keyword.value)})")
        kwargs = "vec![" + ", ".join(kw_parts) + "]" if kw_parts else "Vec::new()"
        return args, kwargs, bool(node.keywords)

    def build_call_invocation(
        self,
        node: ast.Call,
        invoke_simple: Any,
        invoke_dynamic: Any,
        receiver_ast: ast.AST | None = None,
        receiver_is_self: bool = False,
    ) -> str:
        has_splat = any(isinstance(arg, ast.Starred) for arg in node.args) or any(
            keyword.arg is None for keyword in node.keywords
        )
        if not has_splat:
            args_expr, kwargs_expr, has_kw = self.call_args_simple(node)
            return invoke_simple(args_expr, kwargs_expr, has_kw)
        args_temp = self.fresh("args")
        kwargs_temp = self.fresh("kwargs")
        lines = [
            f"let mut {args_temp}: Vec<Value> = Vec::new();",
            f"let mut {kwargs_temp}: Vec<(String, Value)> = Vec::new();",
        ]
        recv_ref = None
        if receiver_ast is not None and not receiver_is_self:
            if isinstance(receiver_ast, ast.Name) and receiver_ast.id in self.local_names:
                recv_ref = "&mut " + local_ident(receiver_ast.id)
            else:
                recv_temp = self.fresh("recv")
                lines.append(f"let mut {recv_temp} = {self.expr(receiver_ast)};")
                recv_ref = "&mut " + recv_temp
        for arg in node.args:
            if isinstance(arg, ast.Starred):
                lines.append(f"pyrt::extend_values(&mut {args_temp}, {self.expr(arg.value)});")
            else:
                lines.append(f"{args_temp}.push({self.expr(arg)});")
        for keyword in node.keywords:
            if keyword.arg is None:
                lines.append(f"pyrt::merge_kwargs(&mut {kwargs_temp}, {self.expr(keyword.value)});")
            else:
                lines.append(f"{kwargs_temp}.push(({rust_string(keyword.arg)}, {self.expr(keyword.value)}));")
        lines.append(invoke_dynamic(args_temp, kwargs_temp, recv_ref))
        return "{ " + " ".join(lines) + " }"

    def expr_call(self, node: ast.Call) -> str:
        func = node.func
        if isinstance(func, ast.Name):
            name = func.id
            if name in self.local_names:
                self.add_issue("call-local-variable", f"calling local variable {name!r} is unsupported", node)
                return 'pyrt::fail("calling a local variable is unsupported")'
            sym = self.mod.symbols.get(name)
            if sym is not None:
                if sym.kind == "function":
                    return self.invoke_local_function(sym, node)
                if sym.kind == "class":
                    return self.invoke_local_class(sym, node)
                self.add_issue("call-noncallable-global", f"global {name!r} is called as a function", node)
                return 'pyrt::fail("global is not callable")'
            if name in self.mod.aliases:
                res = self.mod.aliases[name]
                plan = self.plan_from_resolution(res, node)
                if plan is not None:
                    return self.invoke_plan(plan, node)
            if name == "super":
                self.add_issue("super-unsupported", "super() is unsupported", node)
                return 'pyrt::fail("super() is unsupported by pyrattle")'
            if name in BUILTIN_FUNCS or name in BUILTIN_TYPES:
                return self.invoke_builtin(name, node)
            self.add_issue("unresolved-call", f"call to {name!r} is sent to Python builtins at runtime", node)
            return self.invoke_builtin(name, node)

        if isinstance(func, ast.Attribute):
            flattened = self.flatten_attribute(func)
            if flattened is not None:
                names, root = flattened
                root_is_local = isinstance(root, ast.Name) and (
                    root.id in self.local_names or (self.self_name is not None and root.id == self.self_name)
                )
                if not root_is_local:
                    res = self.resolve_chain_names(names)
                    if res is not None:
                        plan = self.plan_from_resolution(res, node)
                        if plan is not None:
                            return self.invoke_plan(plan, node)
            receiver = func.value
            receiver_is_self = isinstance(receiver, ast.Name) and self.self_name is not None and receiver.id == self.self_name
            return self.invoke_method(receiver, func.attr, node, receiver_is_self)

        self.add_issue("call-target-unsupported", "complex call target is unsupported", node)
        return 'pyrt::fail("complex call target is unsupported")'

    def plan_from_resolution(self, res: Resolution, node: Any) -> Optional[tuple[Any, ...]]:
        if res.kind == "local_ref" and res.symbol is not None:
            if res.symbol.kind == "function":
                return ("local_func", res.symbol)
            if res.symbol.kind == "class":
                return ("local_class", res.symbol)
            if res.symbol.kind == "global":
                self.add_issue("call-global-unsupported", f"global {res.symbol.py_name!r} is called at runtime", node)
                return None
            return None
        if res.kind == "ext_path":
            if len(res.path) == 1:
                return ("rpc", res.py_module, res.path[0])
            return ("rpc", res.py_module + "." + ".".join(res.path[:-1]), res.path[-1])
        if res.kind == "local_module":
            self.add_issue("call-module", "module is called as a function", node)
            return None
        if res.kind == "ext_module":
            self.add_issue("call-module", "module is called as a function", node)
            return None
        return None

    def invoke_plan(self, plan: tuple[Any, ...], node: ast.Call) -> str:
        kind = plan[0]
        if kind == "local_func":
            symbol: Symbol = plan[1]
            base_path = self.path(symbol.module, symbol.rattle_name)

            def simple(args_expr: str, kwargs_expr: str, has_kw: bool) -> str:
                if has_kw:
                    return f"{base_path}_kw({args_expr}, {kwargs_expr})"
                return f"{base_path}({args_expr})"

            def dynamic(args_temp: str, kwargs_temp: str, _recv: Any) -> str:
                return f"{base_path}_kw({args_temp}, {kwargs_temp})"

            return self.build_call_invocation(node, simple, dynamic)
        if kind == "local_class":
            symbol = plan[1]
            base_path = self.path(symbol.module, symbol.rattle_name + "__new")

            def simple2(args_expr: str, kwargs_expr: str, _has_kw: bool) -> str:
                return f"{base_path}({args_expr}, {kwargs_expr})"

            def dynamic2(args_temp: str, kwargs_temp: str, _recv: Any) -> str:
                return f"{base_path}({args_temp}, {kwargs_temp})"

            return self.build_call_invocation(node, simple2, dynamic2)
        if kind == "rpc":
            module_name, function_name = plan[1], plan[2]

            def simple3(args_expr: str, kwargs_expr: str, _has_kw: bool) -> str:
                return f"pyrt::rpc_call({rust_str(module_name)}, {rust_str(function_name)}, {args_expr}, {kwargs_expr})"

            def dynamic3(args_temp: str, kwargs_temp: str, _recv: Any) -> str:
                return f"pyrt::rpc_call({rust_str(module_name)}, {rust_str(function_name)}, {args_temp}, {kwargs_temp})"

            return self.build_call_invocation(node, simple3, dynamic3)
        self.add_issue("call-plan-unsupported", "call target cannot be converted", node)
        return 'pyrt::fail("unsupported call target")'

    def invoke_local_function(self, symbol: Symbol, node: ast.Call) -> str:
        return self.invoke_plan(("local_func", symbol), node)

    def invoke_local_class(self, symbol: Symbol, node: ast.Call) -> str:
        return self.invoke_plan(("local_class", symbol), node)

    def invoke_builtin(self, name: str, node: ast.Call) -> str:
        def simple(args_expr: str, kwargs_expr: str, _has_kw: bool) -> str:
            return f"pyrt::builtin({rust_str(name)}, {args_expr}, {kwargs_expr})"

        def dynamic(args_temp: str, kwargs_temp: str, _recv: Any) -> str:
            return f"pyrt::builtin({rust_str(name)}, {args_temp}, {kwargs_temp})"

        return self.build_call_invocation(node, simple, dynamic)

    def invoke_method(
        self,
        receiver: ast.AST,
        method_name: str,
        node: ast.Call,
        receiver_is_self: bool,
    ) -> str:
        def simple(args_expr: str, kwargs_expr: str, _has_kw: bool) -> str:
            if receiver_is_self:
                return (
                    f"crate::dispatch::call_method(self_, {rust_str(method_name)}, "
                    f"{args_expr}, {kwargs_expr})"
                )
            if isinstance(receiver, ast.Name) and receiver.id in self.local_names:
                ident = local_ident(receiver.id)
                return (
                    f"crate::dispatch::call_method(&mut {ident}, {rust_str(method_name)}, "
                    f"{args_expr}, {kwargs_expr})"
                )
            recv_temp = self.fresh("recv")
            recv_expr = self.expr(receiver)
            return (
                f"{{ let mut {recv_temp} = {recv_expr}; "
                f"crate::dispatch::call_method(&mut {recv_temp}, {rust_str(method_name)}, "
                f"{args_expr}, {kwargs_expr}) }}"
            )

        def dynamic(args_temp: str, kwargs_temp: str, recv_ref: Any) -> str:
            if receiver_is_self:
                return (
                    f"crate::dispatch::call_method(self_, {rust_str(method_name)}, "
                    f"{args_temp}, {kwargs_temp})"
                )
            if recv_ref is None:
                recv_ref = "&mut " + self.fresh("recv_missing")
            return (
                f"crate::dispatch::call_method({recv_ref}, {rust_str(method_name)}, "
                f"{args_temp}, {kwargs_temp})"
            )

        return self.build_call_invocation(
            node,
            simple,
            dynamic,
            receiver_ast=None if receiver_is_self else receiver,
            receiver_is_self=receiver_is_self,
        )

    # ------------------------------------------------------------------
    # Assignments and statements
    # ------------------------------------------------------------------
    def emit_assignment_statements(self, target: ast.AST, value_code: str, indent: str, out: list[str]) -> None:
        pad = indent if isinstance(indent, str) else " " * indent
        if isinstance(target, ast.Name):
            if target.id in self.local_names:
                out.append(f"{pad}{local_ident(target.id)} = {value_code};")
            else:
                out.append(f"{pad}// assignment to non-local {target.id} is skipped")
                self.add_issue("assignment-nonlocal", f"assignment to {target.id!r} outside a tracked local is skipped", target)
            return
        if isinstance(target, (ast.Tuple, ast.List)):
            if any(isinstance(elt, ast.Starred) for elt in target.elts):
                self.add_issue("starred-unpack-unsupported", "starred unpacking target is unsupported", target)
                out.append(f'{pad}pyrt::fail("starred unpacking is unsupported");')
                return
            temp = self.fresh("unpack")
            out.append(f"{pad}let {temp} = pyrt::unpack(&({value_code}), {len(target.elts)});")
            for index, elt in enumerate(target.elts):
                self.emit_assignment_statements(elt, f"{temp}[{index}].clone()", indent, out)
            return
        if isinstance(target, ast.Attribute):
            base = target.value
            if isinstance(base, ast.Name) and self.self_name is not None and base.id == self.self_name:
                out.append(f"{pad}pyrt::setattr(self_, {rust_str(target.attr)}, {value_code});")
            elif isinstance(base, ast.Name) and base.id in self.local_names:
                out.append(
                    f"{pad}pyrt::setattr(&mut {local_ident(base.id)}, {rust_str(target.attr)}, {value_code});"
                )
            else:
                temp = self.fresh("obj")
                out.append(f"{pad}let mut {temp} = {self.expr(base)};")
                out.append(f"{pad}pyrt::setattr(&mut {temp}, {rust_str(target.attr)}, {value_code});")
            return
        if isinstance(target, ast.Subscript):
            if isinstance(target.slice, ast.Slice):
                self.add_issue("slice-assignment-unsupported", "slice assignment is unsupported", target)
                out.append(f'{pad}pyrt::fail("slice assignment is unsupported");')
                return
            index_code = self.expr(target.slice)
            base = target.value
            if isinstance(base, ast.Name) and base.id in self.local_names:
                temp = self.fresh("idx")
                out.append(f"{pad}let {temp} = {index_code};")
                out.append(
                    f"{pad}pyrt::setitem(&mut {local_ident(base.id)}, &{temp}, {value_code});"
                )
            else:
                cont_temp = self.fresh("cont")
                idx_temp = self.fresh("idx")
                out.append(f"{pad}let mut {cont_temp} = {self.expr(base)};")
                out.append(f"{pad}let {idx_temp} = {index_code};")
                out.append(f"{pad}pyrt::setitem(&mut {cont_temp}, &{idx_temp}, {value_code});")
            return
        if isinstance(target, ast.Starred):
            self.add_issue("starred-assignment-unsupported", "starred assignment target is unsupported", target)
            out.append(f'{pad}pyrt::fail("starred assignment is unsupported");')
            return
        self.add_issue("assignment-target-unsupported", "assignment target is unsupported", target)
        out.append(f'{pad}pyrt::fail("unsupported assignment target");')

    def aug_binop_func(self, op: ast.operator) -> Optional[str]:
        mapping = {
            ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "true_div",
            ast.FloorDiv: "floor_div", ast.Mod: "modulo", ast.Pow: "power",
            ast.BitAnd: "bit_and", ast.BitOr: "bit_or", ast.BitXor: "bit_xor",
            ast.LShift: "lshift", ast.RShift: "rshift",
        }
        return mapping.get(type(op))

    def emit_statements(self, statements: list[ast.stmt], indent: int, out: list[str]) -> None:
        pad = " " * indent
        for node in statements:
            self.emit_statement(node, indent, out)

    def emit_statement(self, node: ast.stmt, indent: int, out: list[str]) -> None:
        pad = " " * indent
        if isinstance(node, ast.Expr):
            if isinstance(node.value, ast.Constant) and (
                isinstance(node.value.value, str) or node.value.value is Ellipsis
            ):
                return
            code = self.expr(node.value)
            out.append(f"{pad}let _ = {code};")
            return
        if isinstance(node, ast.Import) or isinstance(node, ast.ImportFrom):
            return
        if isinstance(node, ast.Assign):
            value_code = self.expr(node.value)
            if len(node.targets) == 1:
                self.emit_assignment_statements(node.targets[0], value_code, indent, out)
            else:
                temp = self.fresh("value")
                out.append(f"{pad}let mut {temp} = {value_code};")
                for target in node.targets:
                    self.emit_assignment_statements(target, f"{temp}.clone()", indent, out)
            return
        if isinstance(node, ast.AnnAssign):
            if node.value is not None:
                self.emit_assignment_statements(node.target, self.expr(node.value), indent, out)
            return
        if isinstance(node, ast.AugAssign):
            func = self.aug_binop_func(node.op)
            if func is None:
                self.add_issue("operator-unsupported", f"augmented operator {type(node.op).__name__} is unsupported", node)
                out.append(f'{pad}pyrt::fail("unsupported augmented operator");')
                return
            current = self.expr(node.target)
            value = self.expr(node.value)
            combined = f"pyrt::{func}(({current}), ({value}))"
            if isinstance(node.target, ast.Name):
                self.emit_assignment_statements(node.target, combined, indent, out)
            elif isinstance(node.target, ast.Attribute):
                # Evaluate once for simple self/name targets.
                self.emit_assignment_statements(node.target, combined, indent, out)
            elif isinstance(node.target, ast.Subscript):
                self.emit_assignment_statements(node.target, combined, indent, out)
            else:
                self.add_issue("augassign-unsupported", "augmented assignment target is unsupported", node)
            return
        if isinstance(node, ast.Return):
            if node.value is None:
                out.append(f"{pad}return Value::None;")
            else:
                out.append(f"{pad}return {self.expr(node.value)};")
            return
        if isinstance(node, ast.If):
            test = self.expr(node.test)
            out.append(f"{pad}if pyrt::truthy(&({test})) {{")
            self.emit_statements(node.body, indent + 4, out)
            if node.orelse:
                out.append(f"{pad}}} else {{")
                self.emit_statements(node.orelse, indent + 4, out)
            out.append(f"{pad}}}")
            return
        if isinstance(node, ast.While):
            if node.orelse:
                self.add_issue("while-else-ignored", "while-else block is ignored", node)
            test = self.expr(node.test)
            out.append(f"{pad}while pyrt::truthy(&({test})) {{")
            self.emit_statements(node.body, indent + 4, out)
            out.append(f"{pad}}}")
            return
        if isinstance(node, ast.For):
            if node.orelse:
                self.add_issue("for-else-ignored", "for-else block is ignored", node)
            iter_temp = self.fresh("iter")
            idx_temp = self.fresh("idx")
            item_temp = self.fresh("item")
            out.append(f"{pad}let mut {iter_temp} = pyrt::iter_value(&({self.expr(node.iter)}));")
            out.append(f"{pad}let mut {idx_temp} = 0;")
            out.append(f"{pad}while {idx_temp} < {iter_temp}.len() {{")
            inner = indent + 4
            inner_pad = " " * inner
            out.append(f"{inner_pad}let {item_temp} = {iter_temp}[{idx_temp}].clone();")
            out.append(f"{inner_pad}{idx_temp} += 1;")
            self.emit_assignment_statements(node.target, f"{item_temp}.clone()", inner, out)
            self.emit_statements(node.body, inner, out)
            out.append(f"{pad}}}")
            return
        if isinstance(node, ast.Break):
            out.append(f"{pad}break;")
            return
        if isinstance(node, ast.Continue):
            out.append(f"{pad}continue;")
            return
        if isinstance(node, ast.Pass):
            return
        if isinstance(node, ast.Assert):
            test = self.expr(node.test)
            out.append(f"{pad}if !pyrt::truthy(&({test})) {{")
            out.append(f'{pad}    pyrt::fail("assertion failed");')
            out.append(f"{pad}}}")
            return
        if isinstance(node, ast.Raise):
            out.append(f'{pad}pyrt::fail("Python exception raised");')
            return
        if isinstance(node, ast.Try):
            self.add_issue("try-partial", "try/except handlers are not supported; only try and finally bodies are converted", node)
            self.emit_statements(node.body, indent, out)
            if node.orelse:
                self.add_issue("try-else-ignored", "try-else block is ignored", node)
            self.emit_statements(node.finalbody, indent, out)
            return
        if isinstance(node, (ast.With, ast.AsyncWith)):
            self.add_issue("with-partial", "context manager enter/exit methods are not called; body is converted directly", node)
            for item in node.items:
                value = self.expr(item.context_expr)
                if item.optional_vars is not None:
                    self.emit_assignment_statements(item.optional_vars, value, indent, out)
                else:
                    out.append(f"{pad}let _ = {value};")
            self.emit_statements(node.body, indent, out)
            return
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            self.add_issue("scope-statement-unsupported", "global/nonlocal statement is ignored", node)
            return
        if isinstance(node, ast.Delete):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in self.local_names:
                    out.append(f"{pad}{local_ident(target.id)} = Value::None;")
                else:
                    self.add_issue("delete-unsupported", "delete target other than a local name is unsupported", node)
            return
        if isinstance(node, ast.Match):
            self.add_issue("match-unsupported", "match statement is unsupported", node)
            out.append(f'{pad}pyrt::fail("match statement is unsupported by pyrattle");')
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.add_issue("nested-function-unsupported", f"nested function {node.name!r} is skipped", node)
            out.append(f"{pad}// nested function {node.name} is skipped")
            return
        if isinstance(node, ast.ClassDef):
            self.add_issue("nested-class-unsupported", f"nested class {node.name!r} is skipped", node)
            out.append(f"{pad}// nested class {node.name} is skipped")
            return
        self.add_issue("statement-unsupported", f"statement {type(node).__name__} is unsupported", node)
        out.append(f"{pad}// unsupported statement {type(node).__name__}")


class Project:
    def __init__(
        self,
        source: str,
        crate_name: str,
        root_is_binary: bool,
        bridge_address: str,
        runtime_template: str,
    ) -> None:
        self.source = source
        self.crate_name = crate_name
        self.root_is_binary = root_is_binary
        self.bridge_address = bridge_address
        self.runtime_template = runtime_template
        modules, root, default_crate, discovered_binary = discover_modules(source)
        self.modules = modules
        self.root = root
        self.modules_by_name = {mod.python_name: mod for mod in modules}
        if not crate_name:
            crate_name = default_crate
        self.crate_name = crate_name
        if root_is_binary is None:  # type: ignore[comparison-overlap]
            self.root_is_binary = discovered_binary
        if self.root_is_binary:
            root.rattle_file = "src/main.rs"
        else:
            root.rattle_file = "src/lib.rs"
        for mod in modules:
            prescan_module(mod)
        process_imports(modules, self.modules_by_name)
        for mod in modules:
            for func in mod.functions:
                self.prepare_function(func)
            for cls in mod.classes:
                for method in cls.methods:
                    self.prepare_function(method)
                if cls.is_dataclass and not cls.has_init:
                    self.prepare_dataclass_init(cls)

    def prepare_function(self, func: FunctionInfo) -> None:
        params = func.params
        param_names = set(params["names"])
        if params["vararg"]:
            param_names.add(params["vararg"])
        if params["kwarg"]:
            param_names.add(params["kwarg"])
        assigned = collect_local_names_statements(func.node.body)
        func.assigned_names = assigned
        func.local_names = param_names | assigned
        if params["self_name"]:
            func.local_names.add(params["self_name"])

    def prepare_dataclass_init(self, cls: ClassInfo) -> None:
        names = [field["name"] for field in cls.fields]
        params = {
            "self_name": "self",
            "pos_names": [],
            "kwonly_names": names,
            "names": names,
            "pos_count": len(names),
            "vararg": None,
            "kwarg": None,
            "defaults": {field["name"]: field["value"] if field["has_value"] else None for field in cls.fields},
        }
        # Dataclass fields can be passed positionally in Python.
        params["pos_names"] = names
        params["kwonly_names"] = []
        info = FunctionInfo(
            mod=cls.mod,
            node=cls.node,
            py_name="__init__",
            rattle_name=cls.rattle_name + "__init__",
            is_method=True,
            is_static=False,
            class_info=cls,
            params=params,
        )
        info.local_names = set(names) | {"self"}
        info.assigned_names = set()
        cls.methods.append(info)

    def find_local_base_class(self, cls: ClassInfo) -> Optional[ClassInfo]:
        for base_name in cls.bases_py:
            sym = cls.mod.aliases.get(base_name)
            if sym is not None and sym.kind == "local_ref" and sym.symbol is not None and sym.symbol.kind == "class":
                return sym.symbol.info
            candidate = cls.mod.symbols.get(base_name)
            if candidate is not None and candidate.kind == "class":
                return candidate.info
            full_base = cls.mod.python_name + "." + base_name
            parent_mod = self.modules_by_name.get(full_base)
            if parent_mod is not None:
                continue
        for base_name in cls.bases_py:
            res = self.modules_by_name.get(base_name)
            if res is not None:
                continue
            # Same-package class imported by simple name.
            package = cls.mod.python_name.rsplit(".", 1)[0] if "." in cls.mod.python_name else cls.mod.python_name
            target = self.modules_by_name.get(package)
            if target is not None and base_name in target.class_infos_by_name:
                return target.class_infos_by_name[base_name]
            for mod in self.modules:
                if base_name in mod.class_infos_by_name:
                    return mod.class_infos_by_name[base_name]
        return None

    def class_depth(self, cls: ClassInfo, seen: set[str] | None = None) -> int:
        seen = seen or set()
        key = cls.mod.python_name + "." + cls.py_name
        if key in seen:
            return 0
        seen.add(key)
        base = self.find_local_base_class(cls)
        if base is None:
            return 0
        return 1 + self.class_depth(base, seen)

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------
    def path(self, module: ModuleInfo, name: str) -> str:
        return module.rattle_path + "::" + name

    def module_main_name(self, mod: ModuleInfo) -> str | None:
        if mod.is_root and self.root_is_binary:
            return "__main__"
        return None

    def generate_module(self, mod: ModuleInfo) -> str:
        is_root = mod.is_root
        lines: list[str] = []
        if is_root:
            if self.root_is_binary:
                lines.append("mod pyrt;")
                lines.append("mod dispatch;")
            else:
                lines.append("pub mod pyrt;")
                lines.append("pub mod dispatch;")
            for child in mod.children:
                lines.append(f"pub mod {child};")
            lines.append("")
            lines.append("use crate::pyrt::Value;")
        else:
            lines.append("use crate::pyrt;")
            lines.append("use crate::pyrt::Value;")
            for child in mod.children:
                lines.append(f"pub mod {child};")
        lines.append("")

        for global_def in mod.globals:
            gen = CodeGen(
                self,
                mod,
                local_names=set(),
                self_name=None,
                class_info=None,
                main_name=self.module_main_name(mod),
            )
            value_code = gen.expr(global_def.value_node)
            lines.append(f"pub fn {global_def.rattle_name}() -> Value {{")
            lines.append(f"    {value_code}")
            lines.append("}")
            lines.append("")

        for func in mod.functions:
            self.generate_function(func, lines)
            lines.append("")

        for cls in mod.classes:
            self.generate_class(cls, lines)
            lines.append("")

        if is_root and self.root_is_binary:
            self.generate_main(mod, lines)

        # Trim repeated blank lines.
        cleaned: list[str] = []
        for line in lines:
            if line == "" and cleaned and cleaned[-1] == "":
                continue
            cleaned.append(line)
        return "\n".join(cleaned).rstrip() + "\n"

    def function_defaults_code(self, func: FunctionInfo, mod: ModuleInfo) -> str:
        gen = CodeGen(self, mod, local_names=set(), self_name=None, class_info=None, main_name=None)
        parts: list[str] = []
        for name in func.params["names"]:
            default_node = func.params["defaults"].get(name)
            if default_node is None:
                parts.append('Value::Type(String::from("__required__"))')
            else:
                parts.append(gen.expr(default_node))
                if not isinstance(default_node, (ast.Constant, ast.Name, ast.Attribute)):
                    mod.add_issue(
                        "default-evaluated-per-call",
                        f"default value of parameter {name!r} is evaluated on each call",
                        func.node,
                    )
        if not parts:
            return "Vec::new()"
        return "vec![" + ", ".join(parts) + "]"

    def generate_function(self, func: FunctionInfo, lines: list[str], extra_prefix: str = "") -> None:
        params = func.params
        mod = func.mod
        names = params["names"]
        pos_count = params["pos_count"]
        has_varargs = "true" if params["vararg"] else "false"
        has_kwargs = "true" if params["kwarg"] else "false"
        names_vec = "vec![" + ", ".join(f'"{name}"' for name in names) + "]" if names else "Vec::new()"
        defaults_vec = self.function_defaults_code(func, mod)
        self_name = params["self_name"] if func.is_method and not func.is_static else None

        signature_self = ""
        needs_kwargs = True
        if func.is_method:
            if func.is_static:
                signature = f"pub fn {func.rattle_name}(args: Vec<Value>, kwargs: Vec<(String, Value)>) -> Value {{"
            else:
                signature = (
                    f"pub fn {func.rattle_name}(self_: &mut Value, args: Vec<Value>, "
                    f"kwargs: Vec<(String, Value)>) -> Value {{"
                )
        else:
            signature = f"pub fn {func.rattle_name}_kw(args: Vec<Value>, kwargs: Vec<(String, Value)>) -> Value {{"
            wrapper = (
                f"pub fn {func.rattle_name}(args: Vec<Value>) -> Value {{ "
                f"{func.rattle_name}_kw(args, Vec::new()) }}"
            )
            lines.append(wrapper)

        lines.append(signature)
        indent = "    "
        lines.append(
            f"{indent}let mut __bound = pyrt::bind_args(&args, &kwargs, {names_vec}, {pos_count}, "
            f"{defaults_vec}, {has_varargs}, {has_kwargs});"
        )
        for index, name in enumerate(names):
            lines.append(f"{indent}let mut {local_ident(name)} = __bound[{index}].clone();")
        next_index = len(names)
        if params["vararg"]:
            lines.append(f"{indent}let mut {local_ident(params['vararg'])} = __bound[{next_index}].clone();")
            next_index += 1
        if params["kwarg"]:
            lines.append(f"{indent}let mut {local_ident(params['kwarg'])} = __bound[{next_index}].clone();")

        param_names = set(names)
        if params["vararg"]:
            param_names.add(params["vararg"])
        if params["kwarg"]:
            param_names.add(params["kwarg"])
        to_declare = sorted(func.assigned_names - param_names - ({self_name} if self_name else set()))
        for name in to_declare:
            lines.append(f"{indent}let mut {local_ident(name)} = Value::None;")

        gen = CodeGen(
            self,
            mod,
            local_names=func.local_names,
            self_name=self_name,
            class_info=func.class_info,
            main_name=self.module_main_name(mod),
        )
        self.generate_body_inline(func.node.body, gen, 1, lines)
        if not (func.node.body and isinstance(func.node.body[-1], ast.Return)):
            lines.append(f"{indent}Value::None")
        lines.append("}")

    def generate_body_inline(self, body: list[ast.stmt], gen: CodeGen, indent: int, lines: list[str]) -> None:
        gen.emit_statements(body, indent * 4, lines)

    def dataclass_field_binding(self, cls: ClassInfo, lines: list[str]) -> None:
        names = [field["name"] for field in cls.fields]
        gen = CodeGen(self, cls.mod, local_names=set(names), self_name="self", class_info=cls, main_name=None)
        defaults_parts = []
        for field in cls.fields:
            if field["has_value"] and field["value"] is not None:
                defaults_parts.append(gen.expr(field["value"]))
            else:
                defaults_parts.append('Value::Type(String::from("__required__"))')
        names_vec = "vec![" + ", ".join(f'"{name}"' for name in names) + "]" if names else "Vec::new()"
        defaults_vec = "vec![" + ", ".join(defaults_parts) + "]" if defaults_parts else "Vec::new()"
        lines.append(
            f"    let mut __bound = pyrt::bind_args(&args, &kwargs, {names_vec}, {len(names)}, "
            f"{defaults_vec}, false, false);"
        )
        for index, field in enumerate(cls.fields):
            lines.append(
                f"    pyrt::setattr(self_, {rust_str(field['name'])}, __bound[{index}].clone());"
            )

    def generate_class(self, cls: ClassInfo, lines: list[str]) -> None:
        mod = cls.mod
        cls_path = mod.rattle_path + "::" + cls.rattle_name
        base_names = ", ".join(rust_string(base) for base in cls.bases_py)
        lines.append(
            f"pub fn {cls.rattle_name}__new(args: Vec<Value>, kwargs: Vec<(String, Value)>) -> Value {{"
        )
        lines.append(
            f"    let mut obj = pyrt::new_object({rust_str(cls.py_name)}, vec![{base_names}]);"
        )
        # Install class-level default attributes.
        for field in cls.fields:
            if field["has_value"] and field["value"] is not None:
                gen = CodeGen(self, mod, local_names=set(), self_name=None, class_info=cls, main_name=None)
                value_code = gen.expr(field["value"])
                lines.append(f"    pyrt::setattr(&mut obj, {rust_str(field['name'])}, {value_code});")
            elif field["annotated"]:
                lines.append(f"    pyrt::setattr(&mut obj, {rust_str(field['name'])}, Value::None);")
        init_method = None
        for method in cls.methods:
            if method.py_name == "__init__":
                init_method = method
                break
        if init_method is not None:
            lines.append(f"    {self.path(init_method.mod, init_method.rattle_name)}(&mut obj, args, kwargs);")
        elif cls.is_dataclass:
            # A generated __init__ method exists.
            lines.append(f"    {self.path(cls.mod, cls.rattle_name + '__init__')}(&mut obj, args, kwargs);")
        else:
            base = self.find_local_base_class(cls)
            if base is not None:
                base_init = self.find_init_method(base)
                if base_init is not None:
                    lines.append(f"    {self.path(base_init.mod, base_init.rattle_name)}(&mut obj, args, kwargs);")
                elif args:
                    lines.append('    pyrt::fail("constructor takes no positional arguments");')
            elif args or kwargs:
                lines.append('    pyrt::fail("constructor takes no arguments");')
        lines.append("    obj")
        lines.append("}")
        lines.append("")

        for method in cls.methods:
            if cls.is_dataclass and not cls.has_init and method.py_name == "__init__" and method.rattle_name == cls.rattle_name + "__init__":
                # Generated dataclass __init__.
                lines.append(
                    f"pub fn {cls.rattle_name}__init__(self_: &mut Value, args: Vec<Value>, "
                    f"kwargs: Vec<(String, Value)>) -> Value {{"
                )
                self.dataclass_field_binding(cls, lines)
                lines.append("    Value::None")
                lines.append("}")
                lines.append("")
                continue
            self.generate_function(method, lines)
            lines.append("")

    def find_init_method(self, cls: ClassInfo) -> Optional[FunctionInfo]:
        for method in cls.methods:
            if method.py_name == "__init__":
                return method
        if cls.is_dataclass and not cls.has_init:
            # Dataclass init method is generated directly by generate_class.
            synthetic = FunctionInfo(
                mod=cls.mod,
                node=cls.node,
                py_name="__init__",
                rattle_name=cls.rattle_name + "__init__",
                is_method=True,
                class_info=cls,
            )
            return synthetic
        base = self.find_local_base_class(cls)
        if base is not None:
            return self.find_init_method(base)
        return None

    def generate_main(self, mod: ModuleInfo, lines: list[str]) -> None:
        statements: list[ast.stmt] = []
        for node in mod.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
                continue
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and (
                isinstance(node.value.value, str) or node.value.value is Ellipsis
            ):
                continue
            if is_main_guard(node):
                statements.extend(node.body)
                continue
            if isinstance(node, ast.Assign) or isinstance(node, ast.AnnAssign) or isinstance(node, ast.AugAssign):
                statements.append(node)
            elif isinstance(node, ast.Pass):
                continue
            else:
                statements.append(node)
        local_names = collect_local_names_statements(statements)
        lines.append("fn main() {")
        for name in sorted(local_names):
            lines.append(f"    let mut {local_ident(name)} = Value::None;")
        gen = CodeGen(
            self,
            mod,
            local_names=local_names,
            self_name=None,
            class_info=None,
            main_name="__main__",
        )
        gen.emit_statements(statements, 4, lines)
        lines.append("}")
        lines.append("")

    def generate_dispatch(self) -> str:
        lines = ["use crate::pyrt;", "use crate::pyrt::Value;", ""]
        lines.append(
            "pub fn call_method(obj: &mut Value, name: &str, args: Vec<Value>, "
            "kwargs: Vec<(String, Value)>) -> Value {"
        )
        classes: list[ClassInfo] = []
        for mod in self.modules:
            classes.extend(mod.classes)
        classes.sort(key=lambda cls: -self.class_depth(cls))
        for cls in classes:
            lines.append(f'    if pyrt::is_a(obj, {rust_str(cls.py_name)}) {{')
            for method in cls.methods:
                method_path = self.path(method.mod, method.rattle_name)
                if method.is_static:
                    lines.append(
                        f'        if name == {rust_str(method.py_name)} {{ return {method_path}(args, kwargs); }}'
                    )
                else:
                    lines.append(
                        f'        if name == {rust_str(method.py_name)} {{ return {method_path}(obj, args, kwargs); }}'
                    )
            lines.append("    }")
        lines.append("    pyrt::builtin_method(obj, name, args, kwargs)")
        lines.append("}")
        lines.append("")
        return "\n".join(lines)

    def generate_build_file(self) -> str:
        target = "rattle_binary" if self.root_is_binary else "rattle_library"
        srcs = ", ".join(
            f'"{mod.rattle_file}"' for mod in self.modules
        )
        return (
            f'load("@rules_rattle//rattle:defs.bzl", "{target}")\n\n'
            f'{target}(\n'
            f'    name = "{self.crate_name}",\n'
            f'    srcs = [{srcs}],\n'
            f')\n'
        )

    def generate_report(self, output_dir: Path) -> dict[str, Any]:
        module_reports = []
        total_issues = 0
        converted = 0
        for mod in self.modules:
            issues = [issue.to_dict() for issue in mod.issues]
            total_issues += len(issues)
            status = "partial" if issues else "converted"
            if not issues:
                converted += 1
            module_reports.append({
                "python_module": mod.python_name,
                "rattle_module": mod.rattle_path,
                "rattle_file": mod.rattle_file,
                "status": status,
                "issues": issues,
                "functions": [func.py_name for func in mod.functions] + [
                    cls.py_name + "." + method.py_name
                    for cls in mod.classes
                    for method in cls.methods
                ],
                "classes": [cls.py_name for cls in mod.classes],
                "globals": [sym.py_name for sym in mod.globals],
            })
        report = {
            "tool": "pyrattle",
            "version": "0.1.0",
            "source": self.source,
            "crate_name": self.crate_name,
            "root_kind": "binary" if self.root_is_binary else "library",
            "runtime": "dynamic Value runtime with localhost TCP JSON bridge for CPython packages",
            "bridge_address": self.bridge_address,
            "summary": {
                "modules": len(self.modules),
                "converted": converted,
                "partial": len(self.modules) - converted,
                "issues": total_issues,
            },
            "modules": module_reports,
        }
        (output_dir / "compat_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return report

    def write(self, output_dir: Path) -> dict[str, Any]:
        output_dir.mkdir(parents=True, exist_ok=True)
        src_dir = output_dir / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        runtime = self.runtime_template.replace("__BRIDGE_ADDR__", self.bridge_address.replace("\\", "\\\\").replace('"', '\\"'))
        runtime_path = src_dir / "pyrt.rs"
        runtime_path.write_text(runtime, encoding="utf-8")
        dispatch_path = src_dir / "dispatch.rs"
        dispatch_path.write_text(self.generate_dispatch(), encoding="utf-8")
        for mod in self.modules:
            path = output_dir / mod.rattle_file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(self.generate_module(mod), encoding="utf-8")
        (output_dir / "BUILD.bazel").write_text(self.generate_build_file(), encoding="utf-8")
        report = self.generate_report(output_dir)
        return report


DEFAULT_RUNTIME_PATH = Path(__file__).with_name("runtime.rs.in")


def convert_source(
    source: str,
    output_dir: str | Path,
    crate_name: str = "",
    binary: bool | None = None,
    bridge_address: str = "127.0.0.1:7878",
    runtime_template: str | None = None,
) -> dict[str, Any]:
    template = runtime_template
    if template is None:
        if not DEFAULT_RUNTIME_PATH.is_file():
            raise ConvertError(f"runtime template is missing: {DEFAULT_RUNTIME_PATH}")
        template = DEFAULT_RUNTIME_PATH.read_text(encoding="utf-8")
    if not re.fullmatch(r"[^\s:]+:[0-9]{1,5}", bridge_address):
        raise ConvertError("bridge address must have the form HOST:PORT")
    project = Project(
        source=source,
        crate_name=safe_ident(crate_name, RUST_KEYWORDS) if crate_name else "",
        root_is_binary=binary,  # type: ignore[arg-type]
        bridge_address=bridge_address,
        runtime_template=template,
    )
    return project.write(Path(output_dir))
