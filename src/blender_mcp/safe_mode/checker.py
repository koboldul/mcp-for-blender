"""Reads a script and refuses it unless every part is allowed by `policy.py`.

The author of the script is assumed to have read this file. So the rules do not
look for known tricks; they refuse whatever cannot be worked out by reading:

* a name must be bound in the script, imported, or an allowed builtin;
* `bpy`, its command groups and other modules may only be used as the start of
  a full dotted path, never stored, passed on or renamed;
* an attribute is judged by its name alone, because what it hangs off cannot be
  known (`d = bpy.data; d.texts`);
* commands, and methods that use files, may only be called on the spot.

Paths are the exception: their value is only known in Blender, so the checker
notes where they are and `guard.py` checks them there. The same goes for names
that Blender puts into a path or into code, and for commands that act on what
the open file already holds.
"""

from __future__ import annotations

import ast
import string
from typing import Final, NamedTuple

from . import policy


class SandboxViolation(Exception):
    """A script contains something safe mode does not allow.

    Carries the source line, so whoever wrote the script can fix it.
    """

    def __init__(self, message: str, node_line: int | None = None) -> None:
        self.node_line = node_line
        self.message = message
        super().__init__(f"line {node_line}: {message}" if node_line else message)


class GuardedValue(NamedTuple):
    """An expression whose value `guard.py` checks, and the check it gets."""

    node: ast.expr
    check: str


#: Limits on size. A script beyond these is garbage or an attempt to exhaust
#: the parser.
MAX_CODE_BYTES: Final[int] = 200_000
MAX_AST_NODES: Final[int] = 20_000
MAX_NESTING_DEPTH: Final[int] = 80

#: The kinds of statement and expression a script may contain.
_ALLOWED_NODES: Final[frozenset[type[ast.AST]]] = frozenset(
    {
        ast.Module, ast.Expr, ast.Assign, ast.AugAssign, ast.AnnAssign,
        ast.Delete, ast.Pass, ast.Break, ast.Continue, ast.If, ast.For,
        ast.While, ast.Try, ast.ExceptHandler, ast.Raise, ast.Assert, ast.With,
        ast.withitem, ast.FunctionDef, ast.Return, ast.arguments, ast.arg,
        ast.keyword, ast.Call, ast.Attribute, ast.Name, ast.Load, ast.Store,
        ast.Del, ast.Constant, ast.JoinedStr, ast.FormattedValue, ast.List,
        ast.Tuple, ast.Set, ast.Dict, ast.Subscript, ast.Slice, ast.Starred,
        ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
        ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp,
        ast.comprehension, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv,
        ast.Mod, ast.Pow, ast.LShift, ast.RShift, ast.BitOr, ast.BitXor,
        ast.BitAnd, ast.MatMult, ast.And, ast.Or, ast.Not, ast.UAdd, ast.USub,
        ast.Invert, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Is,
        ast.IsNot, ast.In, ast.NotIn, ast.Lambda,
    }
    | ({ast.TryStar} if hasattr(ast, "TryStar") else set())  # 3.11+
)

#: What an annotation may consist of. It is the one place where a Blender type
#: may be written down freely, so nothing in it may store that type elsewhere.
_ANNOTATION_NODES: Final[tuple[type[ast.AST], ...]] = (
    ast.Name, ast.Attribute, ast.Subscript, ast.Constant, ast.Tuple, ast.List,
    ast.BinOp, ast.BitOr, ast.Load,
)

_NODE_REASONS: Final[dict[str, str]] = {
    "ClassDef": "classes are not allowed; they are how add-ons register themselves",
    "Global": "global is not allowed; pass and return values instead",
    "Nonlocal": "nonlocal is not allowed; pass and return values instead",
    "Yield": "generator functions are not allowed; build a list instead",
    "YieldFrom": "generator functions are not allowed; build a list instead",
    "NamedExpr": "':=' is not allowed; assign on a line of its own",
    "Match": "match is not allowed; use if/elif",
}


def check(code: str) -> list[GuardedValue]:
    """Raise `SandboxViolation` unless `code` is allowed.

    Returns the values `guard.py` still has to check while the script runs.
    """
    checker = _Checker(_parse(code))
    checker.visit(checker.tree)
    return checker.guarded


def _parse(code: str) -> ast.Module:
    if not isinstance(code, str):
        raise SandboxViolation(f"code must be a string, got {type(code).__name__}")
    if len(code.encode("utf-8", errors="replace")) > MAX_CODE_BYTES:
        raise SandboxViolation(f"script exceeds {MAX_CODE_BYTES} bytes")
    if "\x00" in code:
        raise SandboxViolation("script contains a NUL byte")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise SandboxViolation(f"syntax error: {exc.msg}", exc.lineno) from exc
    except (ValueError, MemoryError, RecursionError) as exc:
        raise SandboxViolation(f"unparseable script: {type(exc).__name__}") from exc
    _check_size(tree)
    return tree


def _check_size(tree: ast.AST) -> None:
    """Limit the node count and nesting, without recursing into the nesting."""
    count = 0
    stack: list[tuple[ast.AST, int]] = [(tree, 0)]
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > MAX_AST_NODES:
            raise SandboxViolation(f"script exceeds {MAX_AST_NODES} AST nodes")
        if depth > MAX_NESTING_DEPTH:
            raise SandboxViolation(
                f"script nests deeper than {MAX_NESTING_DEPTH} levels",
                getattr(node, "lineno", None),
            )
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))


def _literal_text(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _writes_many_files(name: str, call: ast.Call) -> bool:
    """Whether this command, called like this, uses `policy.MANY_FILES_OPTIONS`."""
    if any(keyword.arg is None for keyword in call.keywords):
        return False  # "**" can hide the option that decides it
    if name == "cycles.denoise_animation":
        return _keyword(call, "input_filepath") is None
    batch_mode = _keyword(call, "batch_mode")
    is_batch = isinstance(batch_mode, ast.Constant) and batch_mode.value != "OFF"
    return name == "export_scene.fbx" and is_batch


class _Checker(ast.NodeVisitor):
    def __init__(self, tree: ast.Module) -> None:
        self.tree = tree
        self.guarded: list[GuardedValue] = []
        nodes = list(ast.walk(tree))
        self._parents = {
            child: parent for parent in nodes for child in ast.iter_child_nodes(parent)
        }
        self._in_annotation = _nodes_inside(
            annotation
            for node in nodes
            for annotation in (getattr(node, "annotation", None), getattr(node, "returns", None))
            if annotation is not None
        )
        self._in_fstring = _nodes_inside(
            part for node in nodes if isinstance(node, ast.JoinedStr) for part in node.values
        )
        #: Local name -> the module it stands for. The add-on provides `bpy`.
        self._modules: dict[str, str] = {"bpy": "bpy"}
        self._from_imported: set[str] = set()
        for node in nodes:
            self._note_imports(node)
        self._bound = _bound_names(nodes) | self._from_imported

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def _fail(message: str, node: ast.AST) -> None:
        raise SandboxViolation(message, getattr(node, "lineno", None))

    def _guard(self, node: ast.expr, check: str) -> None:
        if node in self._in_fstring:
            self._fail("move this out of the f-string, to a line of its own", node)
        self.guarded.append(GuardedValue(node, check))

    def _is_called(self, node: ast.AST) -> bool:
        parent = self._parents.get(node)
        return isinstance(parent, ast.Call) and parent.func is node

    def _attribute_above(self, node: ast.AST) -> ast.Attribute | None:
        """The `.name` that directly follows `node`, if there is one."""
        parent = self._parents.get(node)
        return parent if isinstance(parent, ast.Attribute) else None

    def _is_condition(self, node: ast.AST) -> bool:
        """Whether `node` is only compared or tested, so its value goes nowhere."""
        parent = self._parents.get(node)
        if isinstance(parent, ast.BoolOp):
            return self._is_condition(parent)
        if isinstance(parent, ast.comprehension):
            return node in parent.ifs
        if isinstance(parent, ast.IfExp) and parent.test is not node:
            return self._is_condition(parent)
        if isinstance(parent, (ast.If, ast.While, ast.IfExp, ast.Assert)):
            return parent.test is node
        if self._is_argument_of(("bool", "len"), node):
            return True
        return isinstance(parent, ast.Compare) or (
            isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not)
        )

    def _is_argument_of(self, functions: tuple[str, ...], node: ast.AST) -> bool:
        """Whether `node` is the first argument of one of these builtins."""
        parent = self._parents.get(node)
        return (
            isinstance(parent, ast.Call)
            and isinstance(parent.func, ast.Name)
            and parent.func.id in functions
            and parent.args[:1] == [node]
        )

    def _is_used_on_the_spot(self, node: ast.AST) -> bool:
        """Whether a list is only looked into, so it cannot be found elsewhere."""
        parent = self._parents.get(node)
        if isinstance(parent, (ast.Attribute, ast.Subscript)):
            return parent.value is node
        if isinstance(parent, (ast.For, ast.comprehension)):
            return parent.iter is node
        return self._is_condition(node) or self._is_argument_of(("enumerate", "list"), node)

    def _written_value(self, node: ast.expr) -> ast.expr | None:
        """What `x.name = value` or `setattr(x, "name", value)` writes, if plain to see."""
        parent = self._parents.get(node)
        if isinstance(parent, ast.Assign) and node in parent.targets:
            return parent.value
        if isinstance(parent, ast.AnnAssign) and parent.target is node:
            return parent.value
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "setattr"
            and len(node.args) == 3
        ):
            return node.args[2]
        return None

    def _module_path(self, node: ast.AST) -> list[str] | None:
        """`["bpy", "ops", "wm", "append"]` for a path that starts at a module."""
        names: list[str] = []
        while isinstance(node, ast.Attribute):
            names.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name) or node.id not in self._modules:
            return None
        return self._modules[node.id].split(".") + names[::-1]

    def _operator_name(self, func: ast.AST) -> str | None:
        """`"wm.append"` when `func` is `bpy.ops.wm.append`."""
        path = self._module_path(func)
        if path is None or path[:2] != ["bpy", "ops"] or len(path) != 4:
            return None
        return ".".join(path[2:])

    # -- structure --------------------------------------------------------

    def generic_visit(self, node: ast.AST) -> None:
        if type(node) not in _ALLOWED_NODES:
            kind = type(node).__name__
            self._fail(_NODE_REASONS.get(kind, f"{kind} is not allowed"), node)
        if node in self._in_annotation and not isinstance(node, _ANNOTATION_NODES):
            self._fail("an annotation may only name types", node)
        super().generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        text = _literal_text(node)
        if text is not None and text.startswith(policy.OWN_SETTINGS_PREFIX):
            self._fail(f"{text!r} names this add-on's own settings", node)

    # -- imports ----------------------------------------------------------

    def _note_imports(self, node: ast.AST) -> None:
        """Record what an import binds, before any use of it is judged."""
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                module = alias.name if alias.asname else root
                self._note_module(alias.asname or root, module, node)
        if not isinstance(node, ast.ImportFrom):
            return
        for alias in node.names:
            name = alias.asname or alias.name
            target = f"{node.module}.{alias.name}"
            if target in policy.MODULES:
                self._note_module(name, target, node)
            else:
                self._from_imported.add(name)

    def _note_module(self, name: str, module: str, node: ast.AST) -> None:
        if self._modules.setdefault(name, module) != module:
            self._fail(f"{name!r} is the name of two different modules", node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name.split(".")[0] == "bpy" and alias.name != "bpy":
                self._fail("use `import bpy` and write full paths such as bpy.ops", node)
            if alias.name not in policy.MODULES:
                self._fail_import(alias.name, node)
            if alias.asname:
                self._fail(
                    f"import {alias.name} without 'as'; safe mode follows modules by name",
                    node,
                )
            self._check_binding(alias.name.split(".")[0], node, imports=True)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        if node.level or module not in policy.MODULES:
            self._fail_import("." * node.level + module, node)
        if module == "bpy":
            self._fail("use `import bpy` and write full paths such as bpy.ops", node)
        allowed = policy.MODULES[module]
        for alias in node.names:
            self._check_imported_name(module, alias.name, allowed, node)
            self._check_binding(alias.asname or alias.name, node, imports=True)

    def _check_imported_name(
        self, module: str, name: str, allowed: frozenset[str] | None, node: ast.AST
    ) -> None:
        if name == "*":
            self._fail("import the names you need instead of '*'", node)
        if f"{module}.{name}" in policy.MODULES:
            return
        if name.startswith("_") or (allowed is not None and name not in allowed):
            self._fail(f"importing {name!r} from {module!r} is not allowed", node)
        if f"{module}.{name}" in policy.DIRECT_CALLS:
            self._fail(
                f"write `import {module.split('.')[0]}` and call {module}.{name}() by its "
                "full name",
                node,
            )

    def _fail_import(self, name: str, node: ast.AST) -> None:
        hint = policy.IMPORT_HINTS.get(name.split(".")[0])
        allowed = "allowed modules: " + ", ".join(sorted(policy.ALLOWED_MODULES))
        self._fail(f"import of {name!r} is not allowed; {hint or allowed}", node)

    # -- names ------------------------------------------------------------

    def _check_binding(self, name: str, node: ast.AST, imports: bool = False) -> None:
        """Refuse to give a new meaning to a name the rules rely on."""
        if name.startswith("__"):
            self._fail(f"{name!r} is a reserved name", node)
        if not imports and (name in self._modules or name in self._from_imported):
            self._fail(f"{name!r} is imported; use another name", node)
        if name in self._modules and name in self._from_imported:
            self._fail(f"{name!r} is imported twice with different meanings", node)
        if (
            name in policy.ALLOWED_BUILTINS
            or name in policy.FORBIDDEN_BUILTINS
            or name in policy.ATTRIBUTE_CALLS
        ):
            self._fail(f"{name!r} is a Python builtin; use another name", node)

    def visit_Name(self, node: ast.Name) -> None:
        name = node.id
        if not isinstance(node.ctx, ast.Load):
            self._check_binding(name, node)
            return
        if name in policy.FORBIDDEN_BUILTINS:
            self._fail(f"{name} is not allowed: {policy.FORBIDDEN_BUILTINS[name]}", node)
        if name == "__name__":
            self._fail(
                "__name__ is not '__main__' here, so code behind that test would never "
                "run; call your function directly",
                node,
            )
        if name in self._modules:
            self._check_module_name(node)
        elif name in policy.ATTRIBUTE_CALLS or name in ("type", "print"):
            self._require_call(node, f"{name}()")
        elif not self._is_known(name):
            self._fail(
                f"unknown name {name!r}; a script may use names it defines or imports, "
                "and common builtins",
                node,
            )

    def _is_known(self, name: str) -> bool:
        return name in self._bound or name in policy.ALLOWED_BUILTINS

    def _require_call(self, node: ast.AST, what: str) -> None:
        if not self._is_called(node):
            self._fail(f"{what} may only be called directly, not passed around", node)

    def _check_module_name(self, node: ast.Name) -> None:
        if self._attribute_above(node) is None and not self._is_hasattr_target(node):
            self._fail(
                f"module {node.id!r} may only be used as the start of a dotted path",
                node,
            )

    def _is_hasattr_target(self, node: ast.AST) -> bool:
        return self._is_argument_of(("hasattr",), node)

    def visit_arg(self, node: ast.arg) -> None:
        self._check_binding(node.arg, node)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self._check_binding(node.name, node)
        self.generic_visit(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        parent = self._parents.get(node)
        if not isinstance(parent, (ast.Call, ast.keyword)):
            self._fail("a lambda may only be passed to a call; use def", node)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if node.decorator_list:
            self._fail("decorators are not allowed", node)
        self._check_binding(node.name, node)
        self.generic_visit(node)

    # -- attributes -------------------------------------------------------

    def visit_Subscript(self, node: ast.Subscript) -> None:
        """`list[bpy.types.Object]` is fine as an annotation, but looking a type
        up in a dictionary would store it there, or put it in the error."""
        if node in self._in_annotation and not self._is_imported_or_builtin(node.value):
            self._fail("an annotation may only name types", node)
        self.generic_visit(node)

    def _is_imported_or_builtin(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self._from_imported or node.id in policy.ALLOWED_BUILTINS
        return self._module_path(node) is not None

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self._check_attribute(node.attr, node, node.value, node.ctx)
        if self._attribute_above(node) is None:
            self._check_module_path(node, node.ctx)
        self.generic_visit(node)

    def _check_attribute(
        self, name: str, node: ast.expr, owner: ast.expr, ctx: ast.expr_context
    ) -> None:
        """Judge `owner.name`. `node` is the expression that yields its value."""
        self._check_attribute_name(name, node)
        if isinstance(ctx, ast.Load):
            self._check_read(name, node, owner)
            return
        is_store = isinstance(ctx, ast.Store)
        written = self._written_value(node) if is_store else None
        if is_store and name in policy.HARMLESS_VALUES and not isinstance(written, ast.Constant):
            self._guard(owner, "on")
        elif name in policy.FORBIDDEN_ASSIGN and not _is_harmless_value(name, written):
            self._fail_assign(name, node)
        if (
            name in ("library", "filepaths", "addons")
            or name in policy.FILE_METHODS
            or name in policy.CONDITION_ONLY
            or name in policy.OUTPUT_SLOTS
        ):
            self._fail(f"{name!r} may not be changed", node)
        if isinstance(owner, ast.Name) and owner.id in self._from_imported:
            self._fail(f"{owner.id!r} is imported and may not be changed", node)
        if name == "name" and is_store and not _is_plain_name(written):
            self._guard(owner, "on")
        if name not in policy.PATH_ATTRIBUTES:
            return
        if isinstance(ctx, ast.Del):
            self._fail(f"{name!r} may not be deleted; set it to '' instead", node)
        self._guard(owner, "on")

    def _fail_assign(self, name: str, node: ast.AST) -> None:
        exception = ""
        if name in policy.HARMLESS_VALUES:
            exception = f". Only {policy.HARMLESS_VALUES[name]} is allowed"
        self._fail(
            f"{name!r} may not be changed: {policy.FORBIDDEN_ASSIGN[name]}{exception}", node
        )

    def _check_attribute_name(self, name: str, node: ast.AST) -> None:
        if name.startswith("_") and name != "__name__":
            self._fail(f"{name!r} is a private name", node)
        # Commands have rules of their own, and one is called import_scene.obj.
        if name in policy.FORBIDDEN_NAMES and self._operator_name(node) is None:
            self._fail(f"{name!r} is not allowed: {policy.FORBIDDEN_NAMES[name]}", node)
        internal = name.startswith("bl_") and name not in policy.ALLOWED_BL_NAMES
        if internal or name.endswith("__internal"):
            self._fail(f"{name!r} is an internal Blender name", node)
        if name.startswith(policy.OWN_SETTINGS_PREFIX):
            self._fail(f"{name!r} is one of this add-on's own settings", node)

    def _check_read(self, name: str, node: ast.expr, owner: ast.expr) -> None:
        if self._operator_name(node) is not None:
            return  # bpy.ops.image.save: commands have rules of their own
        above = self._attribute_above(node)
        following = above.attr if above is not None and isinstance(above.ctx, ast.Load) else None
        if name in policy.CONDITION_ONLY and not self._is_condition(node):
            self._fail(
                f"{name!r} may only be tested, compared or counted: "
                f"{policy.CONDITION_ONLY[name]}",
                node,
            )
        elif name in policy.OUTPUT_SLOTS and not self._is_used_on_the_spot(node):
            self._fail(f"use .{name} directly, without storing it or passing it on", node)
        elif name in policy.FILE_METHODS or name in ("pack", "new", "foreach_set"):
            self._require_call(node, f".{name}()")
        elif name == "format":
            self._check_format_read(node, owner)
        elif name == "filepaths" and following not in policy.READABLE_FILE_PREFERENCES:
            self._fail(
                "only these file preferences may be read, as preferences.filepaths.<name>: "
                + ", ".join(sorted(policy.READABLE_FILE_PREFERENCES)),
                node,
            )
        elif name == "addons" and not self._is_readable_addon(node):
            self._fail(
                f'add-on settings can hold passwords; only addons["{policy.READABLE_ADDON}"] '
                "may be read",
                node,
            )
        elif name == "library" and not (
            self._is_condition(node)
            or following in ("filepath", "name")
            or self._is_library_of_abspath(node)
        ):
            self._fail("a linked library may only be compared, or asked for its filepath", node)

    def _is_library_of_abspath(self, node: ast.expr) -> bool:
        """`bpy.path.abspath(path, library=node)`, which gives back text."""
        keyword = self._parents.get(node)
        call = self._parents.get(keyword) if isinstance(keyword, ast.keyword) else None
        return (
            isinstance(call, ast.Call)
            and keyword.arg == "library"
            and self._module_path(call.func) == ["bpy", "path", "abspath"]
        )

    def _check_format_read(self, node: ast.expr, owner: ast.expr) -> None:
        """`"{}".format()` can read any attribute, so its text must be literal.

        The video settings have a `format` too. Which of the two this is, only
        `guard.py` can tell, unless the value is shown or compared at once.
        """
        if not self._is_called(node):
            shown = isinstance(self._parents.get(node), ast.FormattedValue)
            if not shown and not self._is_condition(node):
                self._guard(node, "setting")
            return
        text = _literal_text(owner)
        if text is None:
            self._fail("only text written out in the script can be formatted; use an f-string", node)
        elif not _only_plain_fields(text):
            self._fail("a format field may not contain '.' or '['; use an f-string", node)

    def _is_readable_addon(self, node: ast.expr) -> bool:
        """`addons["cycles"]`, `addons.get("cycles")` or `"cycles" in addons`."""
        parent = self._parents.get(node)
        if isinstance(parent, ast.Compare):
            return True
        if isinstance(parent, ast.Subscript):
            return _literal_text(parent.slice) == policy.READABLE_ADDON
        if not isinstance(parent, ast.Attribute) or parent.attr != "get":
            return False
        call = self._parents.get(parent)
        return (
            isinstance(call, ast.Call)
            and call.func is parent
            and _literal_text(next(iter(call.args), None)) == policy.READABLE_ADDON
        )

    # -- module paths -----------------------------------------------------

    def _check_module_path(
        self, node: ast.expr, ctx: ast.expr_context, extra: str | None = None
    ) -> None:
        """Judge a whole path such as `bpy.utils.units.to_string`.

        `extra` is the name a `getattr()` adds to the path of its first argument.
        """
        source = node.args[0] if extra is not None and isinstance(node, ast.Call) else node
        path = self._module_path(source)
        if path is None:
            return
        if extra is not None:
            path = [*path, extra]
        dotted = ".".join(path)
        module, names = self._split_module(path)
        if module is None:
            self._fail(f"{dotted} is not allowed", node)
            return
        if not names:
            if not self._is_hasattr_target(node):
                self._fail(f"{dotted} is a module; continue the path to what you need", node)
            return
        allowed = policy.MODULES[module]
        if allowed is not None and names[0] not in allowed:
            only = f"; {module} may be used for: {', '.join(sorted(allowed))}"
            self._fail(f"{dotted} is not allowed{only if module.startswith('os') else ''}", node)
        if f"{module}.{names[0]}" in policy.DIRECT_CALLS and (
            extra is not None or not self._is_called(node)
        ):
            self._fail(f"{dotted} may only be called directly, not passed around", node)
        changes_scene = names[0] in ("data", "context") and len(names) > 1
        if not isinstance(ctx, ast.Load) and not (module == "bpy" and changes_scene):
            self._fail(f"{dotted} may not be changed", node)
        if module == "bpy":
            self._check_bpy_path(names, dotted, node)

    @staticmethod
    def _split_module(path: list[str]) -> tuple[str | None, list[str]]:
        """Split a path where the longest known module name ends."""
        for end in range(len(path), 0, -1):
            module = ".".join(path[:end])
            if module in policy.MODULES:
                return module, path[end:]
        return None, path

    def _check_bpy_path(self, names: list[str], dotted: str, node: ast.expr) -> None:
        if names[0] == "ops":
            self._check_operator_path(names[1:], dotted, node)
        elif names[0] == "types":
            self._check_type_path(names[1:], dotted, node)
        elif names[0] not in ("data", "context"):
            self._check_member_path(names, dotted, node)

    def _check_member_path(self, names: list[str], dotted: str, node: ast.expr) -> None:
        namespace = "bpy"
        for name in names:
            if namespace != "bpy" and name not in policy.BPY_MEMBERS[namespace]:
                self._fail(f"{dotted} is not allowed", node)
            namespace = f"{namespace}.{name}"
            if namespace not in policy.BPY_MEMBERS:
                return
        if not self._is_hasattr_target(node):
            self._fail(f"{dotted} is a module; continue the path to what you need", node)

    def _check_type_path(self, names: list[str], dotted: str, node: ast.expr) -> None:
        """A Blender type gives access to its methods, so it is only compared."""
        if not names:
            if not self._is_hasattr_target(node):
                self._fail("bpy.types may only be followed by a type", node)
            return
        if names[1:2] in (["bl_rna"], ["__name__"]):
            return
        if len(names) > 1 or not (node in self._in_annotation or self._is_type_test(node)):
            self._fail(
                f"{dotted} may only be used in isinstance(), a comparison or an annotation",
                node,
            )

    def _is_type_test(self, node: ast.expr) -> bool:
        parent = self._parents.get(node)
        while (
            isinstance(parent, ast.Tuple)
            or (isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.BitOr))
            or (isinstance(parent, ast.IfExp) and parent.test is not node)
        ):
            node, parent = parent, self._parents.get(parent)
        if isinstance(parent, ast.Compare):
            return True
        return (
            isinstance(parent, ast.Call)
            and isinstance(parent.func, ast.Name)
            and parent.func.id in ("isinstance", "issubclass")
            and parent.args[1:] == [node]
        )

    # -- commands ---------------------------------------------------------

    def _check_operator_path(self, names: list[str], dotted: str, node: ast.expr) -> None:
        if len(names) < 2:
            if not self._is_hasattr_target(node):
                self._fail(f"{dotted} is a command group; continue the path to a command", node)
            return
        if self._is_hasattr_target(node):
            return
        reason = _operator_refusal(names[0], names[1])
        if reason:
            self._fail(f"{dotted} is not allowed: {reason}", node)
        queried = len(names) > 2 and names[2] in policy.OPERATOR_QUERIES
        if not queried and (len(names) > 2 or not self._is_called(node)):
            self._fail(f"{dotted} may only be called directly, not passed around", node)

    def _check_operator_call(self, name: str, node: ast.Call) -> None:
        if any(isinstance(argument, ast.Starred) for argument in node.args):
            self._fail(f"write out the arguments of bpy.ops.{name} instead of using *", node)
        if name in policy.COMMAND_CHECKS:
            self._guard(node.func, policy.COMMAND_CHECKS[name])
        elif any(keyword.arg in ("files", None) for keyword in node.keywords):
            self._guard(node.func, "opening")
        if name == "image.save_as" and _keyword(node, "filepath") is None:
            self._fail("bpy.ops.image.save_as needs filepath=, written out", node)
        is_stored = name in policy.STORES_PATHS
        path_options = policy.STORED_PATH_OPTIONS if is_stored else policy.PATH_OPTIONS
        if _writes_many_files(name, node):
            path_options = policy.MANY_FILES_OPTIONS[name]
        refused = policy.REFUSED_COMMAND_OPTIONS.get(name, {})
        for keyword in node.keywords:
            if keyword.arg is None:
                if refused:
                    self._fail(f"write out the options of bpy.ops.{name}", node)
                self._guard(keyword.value, "stored_options" if is_stored else "options")
                continue
            reason = refused.get(keyword.arg) or policy.REFUSED_OPTIONS.get(keyword.arg)
            if reason:
                self._fail(f"{keyword.arg}= is not allowed: {reason}", node)
            if keyword.arg in path_options:
                self._guard(keyword.value, path_options[keyword.arg])
        self._check_required_option(name, node)
        if name == "node.add_node":
            self._check_node_type(_keyword(node, "type"), node)

    def _check_required_option(self, name: str, node: ast.Call) -> None:
        if name not in policy.REQUIRED_OPTIONS:
            return
        option, values = policy.REQUIRED_OPTIONS[name]
        given = _keyword(node, option)
        if not isinstance(given, ast.Constant) or not any(given.value is v or (
            isinstance(v, str) and given.value == v
        ) for v in values):
            choices = " or ".join(repr(value) for value in values)
            self._fail(f"bpy.ops.{name} needs {option}={choices}, written out", node)

    # -- calls ------------------------------------------------------------

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if node in self._in_annotation:
            self._fail("an annotation may not call anything", node)
        if isinstance(func, ast.Name):
            self._check_named_call(func.id, node)
        elif isinstance(func, ast.Attribute):
            self._check_method_call(func, node)
        elif _attribute_read(func) is not None:
            self._fail("write x.name(...) instead of getattr(x, 'name')(...)", node)
        elif not isinstance(func, ast.Subscript):
            self._fail("give the function a name before calling it", node)
        self.generic_visit(node)

    def _check_named_call(self, name: str, node: ast.Call) -> None:
        if name in policy.FORBIDDEN_BUILTINS:
            self._fail(f"{name}() is not allowed: {policy.FORBIDDEN_BUILTINS[name]}", node)
        if name in policy.ATTRIBUTE_CALLS:
            self._check_attribute_call(name, node)
        elif name == "type":
            self._check_type_call(node)
        elif name == "print":
            self._check_print(node)

    def _check_print(self, node: ast.Call) -> None:
        if any(keyword.arg in (None, "file") for keyword in node.keywords):
            self._fail("print() may not be given file= or **", node)

    def _check_type_call(self, node: ast.Call) -> None:
        """A type can build new types, so `type(x)` is only looked at."""
        if len(node.args) != 1 or node.keywords or isinstance(node.args[0], ast.Starred):
            self._fail("type() takes one argument here; it may not create a class", node)
        above = self._attribute_above(node)
        if above is not None and above.attr in ("__name__", "bl_rna"):
            return
        parent = self._parents.get(node)
        shown = isinstance(parent, ast.FormattedValue) or (
            isinstance(parent, ast.Call)
            and isinstance(parent.func, ast.Name)
            and parent.func.id in ("print", "str", "repr")
        )
        if not shown and not self._is_type_test(node):
            self._fail("type(x) may only be compared, printed or asked for __name__", node)

    def _check_attribute_call(self, name: str, node: ast.Call) -> None:
        """`getattr()` and friends follow the rules of the dotted form."""
        starred = any(isinstance(argument, ast.Starred) for argument in node.args)
        attribute = _literal_text(node.args[1]) if len(node.args) > 1 and not starred else None
        if attribute is None:
            self._fail(f"{name}() needs the attribute's name written out", node)
            return
        if name == "hasattr":
            if attribute.startswith("_") and attribute != "__name__":
                self._fail(f"{attribute!r} is a private name", node)
            return
        ctx = {"getattr": ast.Load(), "setattr": ast.Store(), "delattr": ast.Del()}[name]
        self._check_attribute(attribute, node, node.args[0], ctx)
        self._check_module_path(node, ctx, extra=attribute)

    def _check_method_call(self, func: ast.Attribute, node: ast.Call) -> None:
        operator = self._operator_name(func)
        module_function = ".".join(self._module_path(func) or ())
        if operator is not None:
            self._check_operator_call(operator, node)
        elif module_function in policy.DIRECT_CALLS:
            self._check_module_call(module_function, node)
        elif func.attr in policy.FILE_METHODS:
            self._check_file_call(func, node)
        elif func.attr == "pack" and (node.args or node.keywords):
            self._fail(".pack() may not be given data; it could then be written to a file", node)
        elif func.attr == "new":
            self._check_new_call(func.value, node)
        elif func.attr == "foreach_set":
            self._check_foreach_set(node)

    def _check_module_call(self, name: str, node: ast.Call) -> None:
        self._require_plain_arguments(name, node)
        check = policy.DIRECT_CALLS[name]
        if check is None:
            if node.args or node.keywords:
                self._fail(f"{name}() may not be given anything here", node)
        elif not node.args:
            self._fail(f"{name}() needs its path as the first argument", node)
        else:
            self._guard(node.args[0], check)

    def _check_foreach_set(self, node: ast.Call) -> None:
        """`vertices.foreach_set("co", ...)` writes the attribute it names."""
        self._require_plain_arguments("foreach_set", node)
        if len(node.args) == 1 and not node.keywords:
            return  # `image.pixels.foreach_set(values)` names no attribute
        name = _literal_text(next(iter(node.args), None))
        if name is None:
            self._fail("foreach_set() needs the attribute's name written out", node)
        elif name in {"name", *policy.PATH_ATTRIBUTES, *policy.HARMLESS_VALUES}:
            self._fail(f"set {name!r} on one item at a time", node)
        else:
            self._check_attribute(name, node, node, ast.Store())

    def _require_plain_arguments(self, name: str, node: ast.Call) -> None:
        starred = any(isinstance(argument, ast.Starred) for argument in node.args)
        if starred or any(keyword.arg is None for keyword in node.keywords):
            self._fail(f"write out the arguments of {name}() instead of using * or **", node)

    def _check_file_call(self, func: ast.Attribute, node: ast.Call) -> None:
        self._require_plain_arguments(func.attr, node)
        position, check = policy.FILE_METHODS[func.attr]
        path = node.args[position] if len(node.args) > position else _keyword(node, "filepath")
        if path is not None:
            self._guard(path, check)
        if func.attr in ("save", "save_render"):
            self._guard(func.value, "saved")

    def _check_new_call(self, owner: ast.expr, node: ast.Call) -> None:
        """`nodes.new(type)`, `view_layers.new(name)` or any other `.new()`.

        Which one it is cannot be told, except for the lists that may not be
        stored. So the first argument has to pass the rules for all of them.
        """
        self._require_plain_arguments("new", node)
        first = node.args[0] if node.args else None
        if _attribute_read(owner) in policy.OUTPUT_SLOTS:
            slot_name = first or _keyword(node, "name")
            if slot_name is not None:
                self._guard(slot_name, "part")
            return
        path = _keyword(node, "filepath")
        if path is not None:
            self._guard(path, "file")
        for argument in (first, _keyword(node, "type"), _keyword(node, "name")):
            self._check_node_type(argument, node)

    def _check_node_type(self, kind: ast.expr | None, node: ast.Call) -> None:
        if kind is None:
            return
        name = _literal_text(kind)
        if name is None:
            if not isinstance(kind, ast.Constant):
                self._guard(kind, "node")
            return
        if name in policy.FORBIDDEN_NODES or name.startswith(policy.FORBIDDEN_NODE_PREFIX):
            self._fail(f"{name} nodes read files or run code", node)
        if not _is_plain_name(kind):
            self._fail("a name may not contain a backslash", node)


def _is_harmless_value(name: str, value: ast.expr | None) -> bool:
    return (
        name in policy.HARMLESS_VALUES
        and isinstance(value, ast.Constant)
        and value.value is policy.HARMLESS_VALUES[name]
    )


def _is_plain_name(value: ast.expr | None) -> bool:
    """Whether `value` is written out and has no backslash.

    Freestyle puts the names of view layers and line sets into Python code, and
    a backslash lets a name break out of its quotes there.
    """
    text = _literal_text(value)
    return text is not None and "\\" not in text


def _attribute_read(node: ast.expr) -> str | None:
    """`"name"` for `x.name` and for `getattr(x, "name")`."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and len(node.args) > 1
    ):
        return _literal_text(node.args[1])
    return None


def _nodes_inside(roots) -> set[ast.AST]:
    return {node for root in roots for node in ast.walk(root)}


def _bound_names(nodes: list[ast.AST]) -> set[str]:
    """Every variable, parameter and function in the script, whatever its scope.

    Being too generous here is harmless: knowing a name grants nothing, and
    each use of it is still judged.
    """
    names = {n.id for n in nodes if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
    names |= {n.arg for n in nodes if isinstance(n, ast.arg)}
    return names | {
        n.name for n in nodes if isinstance(n, (ast.FunctionDef, ast.ExceptHandler)) and n.name
    }


def _operator_refusal(group: str, name: str) -> str | None:
    """Why `bpy.ops.group.name` is refused, or None when it is allowed."""
    full_name = f"{group}.{name}"
    if full_name in policy.REFUSED_OPERATORS:
        return policy.REFUSED_OPERATORS[full_name]
    if name in policy.MIXED_GROUPS.get(group, ()):
        return None
    for word, reason in policy.REFUSED_OPERATOR_WORDS.items():
        if word in name:
            return reason
    if group in policy.SCENE_GROUPS:
        return None
    if group in policy.MIXED_GROUPS:
        return "it is not on the list of commands that only work on the open scene"
    return "this group of commands can run code, change settings or belongs to an add-on"


def _only_plain_fields(text: str, nesting: int = 2) -> bool:
    """Whether every `{field}` in `text`, and in their formats, is a bare name.

    Python itself accepts no more than `nesting` levels.
    """
    if nesting == 0:
        return "{" not in text
    try:
        fields = list(string.Formatter().parse(text))
    except ValueError:
        return False
    return all(
        name is None
        or (not set(name) & set(".[") and _only_plain_fields(spec or "", nesting - 1))
        for _, name, spec, _ in fields
    )
