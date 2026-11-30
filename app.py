import json
import re
import sys
from pathlib import Path
from typing import Any


def _find_js_array(html: str, var_name: str = "PRODUCTS") -> str:
    """Находит границы массива, считая скобки, но не считая их внутри строк."""
    m = re.search(rf"\b(?:const|let|var)\s+{re.escape(var_name)}\s*=\s*\[", html)
    if not m:
        raise ValueError(f"Не найдено объявление {var_name}")

    start = m.end() - 1
    depth = 0
    in_str = None
    escaped = False

    for i in range(start, len(html)):
        ch = html[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue

        if ch in ('"', "'"):
            in_str = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return html[start:i + 1]

    raise ValueError("Не найдена закрывающая скобка")


def _quote_keys(s: str) -> str:
    """Оборачивает JS-ключи в кавычки, но только вне строковых литералов."""
    key_re = re.compile(r"(?<=[{,])(\s*)([a-zA-Z_$][a-zA-Z0-9_$]*)(\s*):")

    def _fix(chunk: str) -> str:
        return key_re.sub(r'\1"\2"\3:', chunk)

    out = []
    i, n, last = 0, len(s), 0
    while i < n:
        ch = s[i]
        if ch in ('"', "'"):
            out.append(_fix(s[last:i]))
            j = i + 1
            escaped = False
            while j < n:
                if escaped:
                    escaped = False
                elif s[j] == "\\":
                    escaped = True
                elif s[j] == ch:
                    break
                j += 1
            out.append(s[i:j + 1])
            i = j + 1
            last = i
        else:
            i += 1
    out.append(_fix(s[last:]))
    return "".join(out)


def _js_to_py(js_array: str) -> list[dict[str, Any]]:
    inner = js_array[1:-1]
    inner = _quote_keys(inner)
    inner = re.sub(r",(\s*[}\]])", r"\1", inner)
    return json.loads(f"[{inner}]")


def extract_products(path: str | Path, var_name: str = "PRODUCTS") -> list[dict[str, Any]]:
    html = Path(path).read_text(encoding="utf-8")
    return _js_to_py(_find_js_array(html, var_name=var_name))


def main():
    file_path = "ds/mouse_store.html"
    try:
        products = extract_products(file_path)
        result = json.dumps(products, ensure_ascii=False, indent=2)
        print(result)
        print(type(result))
    except Exception as e:
        print(f"Ошибка: {e}", file=sys.stderr)

if __name__ == '__main__':
    main()