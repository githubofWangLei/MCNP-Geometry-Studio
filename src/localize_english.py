"""Prepare a separate English source tree for the Windows release."""
import argparse
import ast
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
import re
import shutil


ROOT = Path(__file__).resolve().parent
HAN = re.compile(r'[\u3400-\u9fff]')
PLACEHOLDER = re.compile(r'\{(\d+)\}')


def message(node):
    if isinstance(node, ast.JoinedStr):
        text, arguments = [], []
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                text.append('{' + str(len(arguments)) + '}')
                arguments.append(part)
            else:
                text.append(part.value)
        return ''.join(text), arguments
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value, []
    return '', []


def messages(tree):
    def scan(node):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = node.body[0] if node.body else None
            if not (isinstance(doc, ast.Expr) and isinstance(doc.value, ast.Constant)
                    and isinstance(doc.value.value, str)):
                doc = None
        else:
            doc = None
        text, arguments = message(node)
        if HAN.search(text):
            yield node, text, arguments
        if isinstance(node, ast.JoinedStr):
            # Text fragments are part of the complete template.
            for part in arguments:
                yield from scan(part.value)
        else:
            for child in ast.iter_child_nodes(node):
                if child is not doc:
                    yield from scan(child)
    yield from scan(tree)


def translated_node(text, arguments, english):
    if not arguments:
        return ast.Constant(english)
    if sorted(map(int, PLACEHOLDER.findall(english))) != list(range(len(arguments))):
        raise ValueError(f'Incorrect substitutions in {text!r} -> {english!r}')
    parts = PLACEHOLDER.split(english)
    values = [ast.Constant(part) if i % 2 == 0 else arguments[int(part)]
              for i, part in enumerate(parts) if part]
    return ast.JoinedStr(values)


class ArgumentTranslator(ast.NodeTransformer):
    """Translate text embedded in an f-string expression or format specification."""
    def __init__(self, entries):
        self.entries = entries

    def visit_Constant(self,node):
        value = self.entries.get(node.value)
        return node if value is None else ast.Constant(value)

    def visit_JoinedStr(self,node):
        text, arguments = message(node)
        for argument in arguments:
            self.visit(argument)
        value = self.entries.get(text)
        return node if value is None else translated_node(text,arguments,value)


def catalogs():
    result = defaultdict(dict)
    for path in sorted((ROOT/'locales').glob('en_*.json')):
        for file, entries in json.loads(path.read_text(encoding='utf-8-sig')).items():
            for original, english in entries.items():
                if original in result[file]:
                    raise ValueError(f'Duplicate entry in {file}: {original!r}')
                result[file][original] = english
    return result


def prepare(source, entries):
    code = source.read_text(encoding='utf-8-sig')
    data = code.encode()
    offsets = [0]
    for line in data.splitlines(keepends=True):
        offsets.append(offsets[-1]+len(line))
    replacements, used, missing = [], set(), {}
    for node, original, arguments in messages(ast.parse(code)):
        if original not in entries:
            missing.setdefault(original, node.lineno)
            continue
        used.add(original)
        english = entries[original]
        if english == original or english is None:
            continue
        start = offsets[node.lineno-1] + node.col_offset
        end = offsets[node.end_lineno-1] + node.end_col_offset
        translator = ArgumentTranslator(entries)
        translated_args = [translator.visit(deepcopy(argument)) for argument in arguments]
        new = translated_node(original, translated_args, english)
        replacement = ast.unparse(new).encode()
        line_padding = node.end_lineno - node.lineno - replacement.count(b'\n')
        if line_padding > 0:
            replacement = b'(' + replacement + b'\n'*line_padding + b')'
        replacements.append((start, end, replacement))
    # An enclosing replacement already includes its translated expressions.
    boundary = -1
    pieces = []
    last = 0
    for start, end, replacement in sorted(replacements, key=lambda p:(p[0],-p[1])):
        if start < boundary:
            continue
        pieces.extend((data[last:start],replacement))
        last = boundary = end
    pieces.append(data[last:])
    translated = b''.join(pieces)
    compile(translated, str(source), 'exec')
    return translated, used, missing


def python_files():
    for directory in (ROOT, ROOT/'studio_runtime', ROOT/'packaging_hooks'):
        yield from sorted(directory.glob('*.py'))


def stage(destination):
    dictionary = catalogs()
    destination.mkdir(parents=True, exist_ok=False)
    incomplete = {}
    translated = 0
    for source in python_files():
        rel = source.relative_to(ROOT)
        target = destination/rel
        target.parent.mkdir(parents=True, exist_ok=True)
        entries = dictionary.get(rel.as_posix())
        if entries is None:
            shutil.copy2(source,target)
            continue
        data, used, missing = prepare(source,entries)
        if set(entries)-used:
            raise ValueError(f'Stale keys in {rel}: {sorted(set(entries)-used)!r}')
        translated += len(used)
        if missing:
            incomplete[rel.as_posix()] = missing
        target.write_bytes(data)
    for name in ('assets','native','examples'):
        shutil.copytree(ROOT/name,destination/name)
    edition = destination/'studio_edition.py'
    edition.write_text(edition.read_text(encoding='utf-8').replace(
        'ENGLISH = False','ENGLISH = True',1),encoding='utf-8')
    for path in (ROOT/'locales'/'en_assets').glob('*.json'):
        shutil.copy2(path,destination/'assets'/path.name)
    (destination/'localization_audit.json').write_text(json.dumps(
        dict(entries=translated, unclassified=incomplete),ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'{translated} catalog entries, {sum(len(x) for x in incomplete.values())} unclassified strings')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--inventory', nargs='+')
    group.add_argument('--stage', type=Path)
    args = parser.parse_args()
    if args.inventory:
        result = {}
        for path in map(Path,args.inventory):
            result[path.as_posix()] = {text:node.lineno for node,text,_ in
                                      messages(ast.parse(path.read_text(encoding='utf-8-sig')))}
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        stage(args.stage.resolve())


if __name__ == '__main__':
    main()
