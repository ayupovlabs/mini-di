"""Генератор docstring-стабов в Google-стиле.

Использование:
    python scripts/gen_docstrings.py src/mini_di/container.py
    python scripts/gen_docstrings.py src/ --augment
    python scripts/gen_docstrings.py src/ --check   # только отчёт, без записи

Правила:
  - Нет docstring'а  → вставить шаблон (Summary + Args/Returns/Raises).
  - Есть docstring   → не трогать (по умолчанию).
  - --augment        → дописать отсутствующие секции Args/Returns/Raises
                       в существующий docstring, не затирая текст.
"""

from __future__ import annotations

import argparse
import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Модель
# ---------------------------------------------------------------------------


@dataclass
class Param:
    name: str
    annotation: str | None
    default: str | None
    kind: str  # "pos", "kwonly", "vararg", "kwarg"


@dataclass
class Target:
    node: ast.AST
    kind: str  # "function" | "method" | "class"
    qualname: str
    params: list[Param] = field(default_factory=list)
    returns: str | None = None
    raises: list[str] = field(default_factory=list)
    has_docstring: bool = False


# ---------------------------------------------------------------------------
# Извлечение сигнатуры
# ---------------------------------------------------------------------------


def _ann(node: ast.expr | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _collect_params(args: ast.arguments) -> list[Param]:
    out: list[Param] = []
    posonly = list(args.posonlyargs)
    normal = list(args.args)
    # self/cls не считаем зависимостью и не документируем
    for i, a in enumerate(posonly + normal):
        if i == 0 and a.arg in ("self", "cls"):
            continue
        out.append(Param(a.arg, _ann(a.annotation), None, "pos"))
    for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        out.append(Param(a.arg, _ann(a.annotation), _ann(d), "kwonly"))
    if args.vararg:
        out.append(Param(args.vararg.arg, _ann(args.vararg.annotation), None, "vararg"))
    if args.kwarg:
        out.append(Param(args.kwarg.arg, _ann(args.kwarg.annotation), None, "kwarg"))
    return out


def _collect_raises(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    seen: list[str] = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            name = _ann(node.exc.func)
            if name and name not in seen:
                seen.append(name)
        elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Name):  # noqa: SIM102
            if node.exc.id not in seen:
                seen.append(node.exc.id)
    return seen


def collect_targets(tree: ast.Module) -> list[Target]:
    targets: list[Target] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                targets.append(
                    Target(
                        node=child,
                        kind="class",
                        qualname=f"{prefix}{child.name}",
                        has_docstring=ast.get_docstring(child) is not None,
                    )
                )
                visit(child, prefix=f"{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_method = isinstance(node, ast.ClassDef)
                targets.append(
                    Target(
                        node=child,
                        kind="method" if is_method else "function",
                        qualname=f"{prefix}{child.name}",
                        params=_collect_params(child.args),
                        returns=_ann(child.returns),
                        raises=_collect_raises(child),
                        has_docstring=ast.get_docstring(child) is not None,
                    )
                )
                visit(child, prefix=f"{child.name}.")
            else:
                visit(child, prefix=prefix)

    visit(tree, prefix="")
    return targets


# ---------------------------------------------------------------------------
# Рендер docstring'а
# ---------------------------------------------------------------------------


def _indent(text: str, spaces: int) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line else line for line in text.splitlines())


def render_stub(t: Target, indent: int) -> str:
    """Шаблон Google-style docstring'а (без обрамляющих кавычек)."""
    lines: list[str] = []

    if t.kind == "class":
        lines.append(f"{t.qualname}: описание класса.")
        lines.append("")
        lines.append("Attributes:")
        lines.append("    attribute_name: описание атрибута.")
        return "\n".join(lines)

    # function / method
    lines.append("Summary одной строкой.")
    lines.append("")
    lines.append("Дополнительное описание (опционально).")

    if t.params:
        lines.append("")
        lines.append("Args:")
        for p in t.params:
            if p.kind == "vararg":
                lines.append(f"    *{p.name}: описание.")
            elif p.kind == "kwarg":
                lines.append(f"    **{p.name}: описание.")
            else:
                lines.append(f"    {p.name}: описание.")

    if t.returns and t.returns != "None":
        lines.append("")
        lines.append("Returns:")
        lines.append(f"    {t.returns}: описание.")

    if t.raises:
        lines.append("")
        lines.append("Raises:")
        for exc in t.raises:
            lines.append(f"    {exc}: условие, при котором кидается.")

    return "\n".join(lines)


def _sections_present(doc: str) -> set[str]:
    found: set[str] = set()
    for line in doc.splitlines():
        stripped = line.strip()
        for sec in (
            "Args:",
            "Returns:",
            "Raises:",
            "Attributes:",
            "Yields:",
            "Example:",
        ):
            if stripped.startswith(sec):
                found.add(sec)
    return found


def augment_docstring(existing: str, t: Target) -> str:
    """Дописать отсутствующие секции, не затирая существующий текст."""
    present = _sections_present(existing)
    additions: list[str] = []

    if t.params and "Args:" not in present:
        block = ["Args:"]
        for p in t.params:
            name = (
                f"*{p.name}"
                if p.kind == "vararg"
                else f"**{p.name}"
                if p.kind == "kwarg"
                else p.name
            )
            block.append(f"    {name}: описание.")
        additions.append("\n".join(block))

    if t.returns and t.returns != "None" and "Returns:" not in present:
        additions.append(f"Returns:\n    {t.returns}: описание.")

    if t.raises and "Raises:" not in present:
        block = ["Raises:"]
        for exc in t.raises:
            block.append(f"    {exc}: условие, при котором кидается.")
        additions.append("\n".join(block))

    if not additions:
        return existing

    return existing.rstrip() + "\n\n" + "\n\n".join(additions)


# ---------------------------------------------------------------------------
# Запись в AST
# ---------------------------------------------------------------------------


def _make_docstring_node(text: str, indent: int) -> ast.Expr:
    return ast.Expr(value=ast.Constant(value=_indent(text, indent)))


def apply_changes(source: str, path: Path, augment: bool) -> tuple[str, int]:
    tree = ast.parse(source)

    targets = collect_targets(tree)
    changed = 0

    for t in targets:
        node = t.node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue

        body = node.body
        if not body:
            continue

        first = body[0]
        has_doc = (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        )

        # indent тела (колонка первого statement'а)
        indent = first.col_offset if hasattr(first, "col_offset") else node.col_offset + 4

        if not has_doc:
            new_doc = _make_docstring_node(render_stub(t, indent), indent)
            new_doc.col_offset = indent
            new_doc.lineno = first.lineno
            body.insert(0, new_doc)
            changed += 1
            continue

        if augment:
            existing = first.value.value
            updated = augment_docstring(existing, t)
            if updated != existing:
                first.value.value = _indent(updated, indent)
                changed += 1

    if changed == 0:
        return source, 0

    ast.fix_missing_locations(tree)
    new_source = ast.unparse(tree)
    return new_source, changed


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def iter_files(targets: list[str]) -> list[Path]:
    files: list[Path] = []
    for t in targets:
        p = Path(t)
        if p.is_dir():
            files.extend(sorted(p.rglob("*.py")))
        elif p.is_file() and p.suffix == ".py":
            files.append(p)
        else:
            print(f"skip: {t} (not a .py file or dir)", file=sys.stderr)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="+", help="файлы или каталоги")
    parser.add_argument(
        "--augment",
        action="store_true",
        help="дополнять существующие docstring'и секциями",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="не писать, только показать, что изменилось бы",
    )
    parser.add_argument(
        "--format", action="store_true", help="прогнать результат через `ruff format -`"
    )
    args = parser.parse_args(argv)

    total_files = 0
    total_changes = 0

    for path in iter_files(args.targets):
        source = path.read_text(encoding="utf-8")
        try:
            new_source, changed = apply_changes(source, path, args.augment)
        except SyntaxError as exc:
            print(f"{path}: syntax error: {exc}", file=sys.stderr)
            continue

        if changed == 0:
            continue

        total_files += 1
        total_changes += changed

        if args.check:
            print(f"{path}: {changed} docstring(s) would change")
            continue

        if args.format:
            import subprocess

            proc = subprocess.run(
                ["ruff", "format", "-"],
                input=new_source,
                text=True,
                capture_output=True,
            )
            if proc.returncode == 0:
                new_source = proc.stdout
            else:
                print(f"{path}: ruff format failed: {proc.stderr}", file=sys.stderr)

        path.write_text(new_source, encoding="utf-8")
        print(f"{path}: {changed} docstring(s) updated")

    print(f"\nИтого: {total_changes} изменений в {total_files} файле(ах).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
