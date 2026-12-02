import re
import json
import logging
from typing import Any
from pathlib import Path

from services.parser import ParserBase
from services.exceptions import ParserError, FileNotFoundError

logger = logging.getLogger(__name__)

@ParserBase.register
class Parser(ParserBase):
    SOURCE_CODE = "html"

    COMMON_KEYS = {
        "key", "id", "type", "value", "name", "data", "items", "rows",
        "state", "searchable", "activeImg", "index", "length",
        "result", "output", "text", "href", "src", "url", "label",
        "title", "description", "content", "children", "parent", "child",
        "tag", "class", "className", "style", "props", "attrs",
    }

    FILTERED_VARS = ("state", "searchable", "rows", "activeImg")

    PRODUCT_LIKE_KEYS = {"name", "price", "brand", "fullName", "shortName", "model", "description"}
    PRODUCT_REQUIRED_KEYS = {"brand", "fullName", "shortName", "model", "category", "specs", "images", "image", "type", "capacity"}

    def _is_product_array(self, items: list) -> bool:
        if not items or not isinstance(items, (list, tuple)):
            return False
        sample = items[0] if isinstance(items, (list, tuple)) else items
        if not isinstance(sample, dict):
            return False
        has_required = sum(1 for k in self.PRODUCT_REQUIRED_KEYS if k in sample) >= 1
        has_common = sum(1 for k in self.PRODUCT_LIKE_KEYS if k in sample) >= 2
        return has_required and has_common

    def start(self, path):
        logger.info("Начало парсинга файлов...")
        results = []
        errors = []
        try:
            products = self.extract_products(path)
            if not products:
                logger.info("Нет товаров для парсинга: %s", path)
                return []
            source_code = path.stem
            for product in products:
                product["_source_code"] = source_code
            results = products
            logger.info("Успешно распарсено %d товаров из %s", len(products), path)
        except ParserError as e:
            errors.append({"file": path, "error": str(e)})
            logger.error("Ошибка парсинга %s: %s", path, e)
        except Exception as e:
            errors.append({"file": path, "error": str(e)})
            logger.error("Неожиданная ошибка при парсинге %s: %s", path, e)
        logger.info("Парсинг завершён. Всего товаров: %d, ошибок: %d", len(results), len(errors))
        if errors:
            logger.warning("Ошибки парсинга: %s", errors)
        return results

    def _find_all_arrays(self, html: str) -> list[tuple[str, int, int]]:
        pattern = re.compile(
            r"\b(?:const|let|var)\s+([a-zA-Z_$][a-zA-Z0-9_$]*)\s*=\s*\["
        )
        results = []
        for m in pattern.finditer(html):
            var_name = m.group(1)
            if var_name in self.FILTERED_VARS:
                continue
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
                        results.append((var_name, start, i + 1))
                        break
        return results

    def extract_products(
        self,
        path: str | Path,
        preferred_var_name: str = "PRODUCTS",
    ) -> list[dict[str, Any]]:
        try:
            html = Path(path).read_text(encoding="utf-8")
            try:
                js_array = self._find_js_array(html, var_name=preferred_var_name)
                items = self._js_to_py(js_array, html)
                if self._is_product_array(items):
                    return items
            except ValueError:
                pass
            candidates = self._find_all_arrays(html)
            for var_name, start, end in candidates:
                try:
                    snippet = html[start:end]
                    items = self._js_to_py(snippet, html)
                    if self._is_product_array(items):
                        logger.info(
                            "Найден массив товаров '%s' в %s (%d шт.)",
                            var_name, Path(path).name, len(items),
                        )
                        return items
                except (json.JSONDecodeError, ValueError):
                    continue
            logger.info("Нет массивов с товарами в %s", Path(path).name)
            return []
        except FileNotFoundError:
            raise
        except Exception as e:
            msg = f"Ошибка парсинга {path}: {e}"
            logger.error(msg)
            raise ParserError(msg) from e

    def _find_js_array(self, html: str, var_name: str = "PRODUCTS") -> str:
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

    def _skip_string(self, s: str, i: int) -> int:
        if i >= len(s):
            return i
        quote = s[i]
        j = i + 1
        escaped = False
        while j < len(s):
            if escaped:
                escaped = False
            elif s[j] == "\\":
                escaped = True
            elif s[j] == quote:
                return j + 1
            j += 1
        return i

    def _quote_keys(self, s: str) -> str:
        key_re = re.compile(r"(?<=[{,])(\s*)([a-zA-Z_$][a-zA-Z0-9_$]*)(\s*):")

        def _fix(chunk: str) -> str:
            return key_re.sub(r'\1"\2"\3:', chunk)

        out = []
        i, n, last = 0, len(s), 0
        while i < n:
            ch = s[i]
            if ch == '"':
                out.append(_fix(s[last:i]))
                end = self._skip_string(s, i)
                out.append(s[i:end])
                i = end
                last = i
            elif ch == "'":
                out.append(_fix(s[last:i]))
                end = self._skip_string(s, i)
                inner = s[i + 1:end - 1]
                inner = inner.replace('\\', '\\\\').replace('"', '\\"')
                out.append(f'"{inner}"')
                i = end
                last = i
            elif ch == "`":
                out.append(_fix(s[last:i]))
                end = self._skip_string(s, i)
                out.append(s[i:end])
                i = end
                last = i
            else:
                i += 1
        out.append(_fix(s[last:]))
        return "".join(out)

    def _replace_js_vars(self, js_array: str, html: str) -> str:
        var_pattern = re.compile(
            r"(?:const|let|var)\s+([a-zA-Z_$][a-zA-Z0-9_$]*)\s*=\s*([\s\S]*?)(?:;|\n)"
        )
        vars_map = {}

        for m in var_pattern.finditer(html):
            name = m.group(1)
            value = m.group(2).strip()

            if name in self.COMMON_KEYS:
                continue

            if (value.startswith('"') and value.endswith('"')) or \
               (value.startswith("'") and value.endswith("'")):
                vars_map[name] = value

            elif value.startswith('`') and value.endswith('`'):
                inner = value[1:-1]
                inner = inner.replace('\\', '\\\\').replace('"', '\\"')
                vars_map[name] = f'"{inner}"'
            elif value.lower() == "null":
                vars_map[name] = "null"
            elif value.lower() == "true":
                vars_map[name] = "true"
            elif value.lower() == "false":
                vars_map[name] = "false"
            else:
                vars_map[name] = "null"

        for name in sorted(vars_map.keys(), key=len, reverse=True):
            js_array = re.sub(
                rf"(?<![a-zA-Z0-9_$]){re.escape(name)}(?![a-zA-Z0-9_$])",
                vars_map[name],
                js_array,
            )

        return js_array

    def _js_to_py(self, js_array: str, html: str = "") -> list[dict[str, Any]]:
        inner = js_array[1:-1]
        inner = self._quote_keys(inner)
        inner = self._replace_js_vars(inner, html)
        inner = re.sub(r",(\s*[}\]])", r"\1", inner)
        return json.loads(f"[{inner}]")

    def _find_js_arrays(self, html: str) -> dict[str, int]:
        pattern = re.compile(
            r"(?:const|let|var)\s+([a-zA-Z_$][a-zA-Z0-9_$]*)\s*=\s*\[([\s\S]*?)\];"
        )
        results = {}
        for m in pattern.finditer(html):
            name = m.group(1)
            content = m.group(2)
            if name in self.FILTERED_VARS:
                continue
            results[name] = len(content)
        return results

    def _auto_extract(self, path: str | Path) -> dict[str, Any]:
        html = Path(path).read_text(encoding="utf-8")
        found = self._find_js_arrays(html)

        results = {}
        for var_name, length in found.items():
            try:
                js_array = self._find_js_array(html, var_name)
                results[var_name] = self._js_to_py(js_array, html)
            except Exception as e:
                results[var_name] = f"Ошибка парсинга: {e}"

        return results

if __name__ == '__main__':
    result = Parser().start()
    with open('result.json', 'w') as file:
        json.dump(result, file ,indent=True)
