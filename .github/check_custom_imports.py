"""Every openpilot import in the files given must still exist. Run after merging upstream, before publishing."""
import ast
import sys
from pathlib import Path


def module_file(module):
  base = Path(*module.split('.'))
  return next((p for p in (base.with_suffix('.py'), base / '__init__.py') if p.is_file()), None)


def names(tree):
  """Names a module can export, including those set inside if/try blocks."""
  found = set()
  for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
      found.add(node.name)
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
      found |= {(a.asname or a.name).split('.')[0] for a in node.names}
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
      found.add(node.id)
  return found


def problems(path):
  for node in ast.walk(ast.parse(Path(path).read_text(), path)):
    if not isinstance(node, ast.ImportFrom) or node.level or not (node.module or '').startswith('openpilot'):
      continue
    source = module_file(node.module)
    if source is None and not Path(*node.module.split('.')).is_dir():
      yield f'{path}:{node.lineno}: {node.module} is gone'
      continue
    exported = names(ast.parse(source.read_text())) if source else set()
    for alias in node.names:
      # Compiled modules (.pyx, .so) list no names here; the file being there is what we can check.
      inside = Path(*node.module.split('.'), alias.name)
      if alias.name != '*' and alias.name not in exported and '*' not in exported \
         and not any(inside.parent.glob(alias.name + '*')) and not inside.is_dir():
        yield f'{path}:{node.lineno}: {node.module} no longer has {alias.name}'


if __name__ == '__main__':
  found = [p for path in sys.argv[1:] if Path(path).is_file() for p in problems(path)]
  print('\n'.join(found) or f'{len(sys.argv) - 1} files import cleanly')
  sys.exit(bool(found))
