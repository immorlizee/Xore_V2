"""Built-in (n8n-style) node operations for the workflow runner.

These are real, standard-library-only implementations — not decorative nodes.
Inputs already have ``$node`` references resolved by the engine, so every
operation works on plain Python values and can be chained through the DAG.
External "app" integrations are deliberately NOT implemented here: in this
project they are provided by the dynamic API dictionary / code modules.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html as html_lib
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime, timezone
from typing import Any, Callable

from app.services.files import store as file_store


class BuiltinError(RuntimeError):
    """A builtin node failed; the message is surfaced on the canvas."""


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise BuiltinError(f"not a number: {value!r}") from exc


def _json_value(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def _items(value: Any) -> list[Any]:
    value = _json_value(value)
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        # A dict of items (common when bound to a single upstream result).
        if "items" in value and isinstance(value["items"], list):
            return value["items"]
        return [value]
    return [value]


def _field(item: Any, field: str | None) -> Any:
    if not field:
        return item
    value: Any = item
    for part in field.split("."):
        if isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


def _compare(actual: Any, operator: str, expected: Any) -> bool:
    op = (operator or "eq").lower()
    if op == "exists":
        return actual is not None
    if op == "is_empty":
        return actual is None or actual == "" or actual == [] or actual == {}
    if op == "contains":
        return str(expected) in str(actual if actual is not None else "")
    if op == "startswith":
        return str(actual if actual is not None else "").startswith(str(expected))
    if op == "regex":
        return re.search(str(expected), str(actual if actual is not None else "")) is not None
    if op in {"gt", "gte", "lt", "lte"}:
        try:
            left, right = _num(actual), _num(expected)
        except BuiltinError:
            left, right = str(actual), str(expected)
        return {
            "gt": left > right, "gte": left >= right,
            "lt": left < right, "lte": left <= right,
        }[op]
    if op == "ne":
        return actual != expected and str(actual) != str(expected)
    # eq: tolerate string/number mismatch from form inputs
    return actual == expected or str(actual) == str(expected)


def _aggregate(values: list[Any], action: str) -> Any:
    action = (action or "count").lower()
    if action == "count":
        return len(values)
    if action == "collect":
        return values
    clean = [_num(v) for v in values if v is not None]
    if not clean:
        return 0
    if action == "sum":
        return sum(clean)
    if action == "avg":
        return sum(clean) / len(clean)
    if action == "min":
        return min(clean)
    if action == "max":
        return max(clean)
    raise BuiltinError(f"unknown aggregate action '{action}'")


# --------------------------------------------------------------------------
# individual operations
# --------------------------------------------------------------------------

def _trigger(op: str, inputs: dict[str, Any]) -> Any:
    return {
        "trigger": op,
        "payload": _json_value(inputs.get("payload") or {}),
        "firedAt": datetime.now(timezone.utc).isoformat(),
    }


def _op_if(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    field, operator, expected = inputs.get("field"), inputs.get("operator", "eq"), inputs.get("value")
    matched = [i for i in items if _compare(_field(i, str(field) if field else None), str(operator), expected)]
    return {"matched": bool(matched), "branch": "true" if matched else "false", "result": matched, "count": len(matched)}


def _op_switch(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    rules = _json_value(inputs.get("rules") or [])
    if not isinstance(rules, list):
        raise BuiltinError("rules must be a list of {field, operator, value, output}")
    routes: dict[str, list[Any]] = {}
    for item in items:
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict):
                continue
            if _compare(_field(item, str(rule.get("field") or "")), str(rule.get("operator", "eq")), rule.get("value")):
                name = str(rule.get("output") or index)
                routes.setdefault(name, []).append(item)
                break
        else:
            routes.setdefault("fallback", []).append(item)
    return {"routes": routes, "outputs": len(routes), "result": routes}


def _op_filter(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    field, operator, expected = inputs.get("field"), inputs.get("operator", "eq"), inputs.get("value")
    return [i for i in items if _compare(_field(i, str(field) if field else None), str(operator), expected)]


def _op_merge(inputs: dict[str, Any]) -> Any:
    sources = _json_value(inputs.get("sources") or [])
    if not isinstance(sources, list):
        sources = [sources]
    lists = [_items(s) for s in sources]
    mode = str(inputs.get("mode") or "append").lower()
    if mode in {"append", "combine"} and all(isinstance(x, dict) for lst in lists for x in lst):
        merged: dict[str, Any] = {}
        for lst in lists:
            for item in lst:
                merged.update(item)
        return merged
    if mode == "multiplex":
        if len(lists) < 2:
            return lists[0] if lists else []
        result: list[dict[str, Any]] = []
        for left in lists[0]:
            for right in lists[1]:
                result.append({**(left if isinstance(left, dict) else {"left": left}),
                               **(right if isinstance(right, dict) else {"right": right})})
                if len(result) >= 1000:
                    return result
        return result
    return [x for lst in lists for x in lst]


def _op_split_in_batches(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    try:
        size = max(1, int(inputs.get("batchSize") or 10))
    except (TypeError, ValueError):
        size = 10
    batches = [items[i:i + size] for i in range(0, len(items), size)]
    return {"batches": batches, "batchCount": len(batches), "totalItems": len(items)}


def _op_stop_and_error(inputs: dict[str, Any]) -> Any:
    raise BuiltinError(str(inputs.get("message") or "Stopped by Stop and Error node"))


def _op_compare_datasets(inputs: dict[str, Any]) -> Any:
    left, right = _items(inputs.get("left")), _items(inputs.get("right"))
    field = inputs.get("field")
    key = lambda item: _field(item, str(field)) if field else json.dumps(item, sort_keys=True, default=str)
    lkeys, rkeys = {str(key(i)): i for i in left}, {str(key(i)): i for i in right}
    return {
        "added": [rkeys[k] for k in rkeys.keys() - lkeys.keys()],
        "removed": [lkeys[k] for k in lkeys.keys() - rkeys.keys()],
        "common": [lkeys[k] for k in lkeys.keys() & rkeys.keys()],
        "changed": [rkeys[k] for k in lkeys.keys() & rkeys.keys() if lkeys[k] != rkeys[k]],
    }


def _op_edit_fields(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    fields = _json_value(inputs.get("fields") or {})
    if not isinstance(fields, dict):
        raise BuiltinError("fields must be an object {name: value}")
    mode = str(inputs.get("mode") or "merge").lower()
    out = []
    for item in items:
        base = item if isinstance(item, dict) else {"value": item}
        if mode == "keep":
            out.append({k: fields.get(k, base.get(k)) for k in fields})
        else:
            out.append({**base, **fields})
    return out if len(out) != 1 else out[0]


def _op_aggregate(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    field, action = inputs.get("field"), str(inputs.get("action") or "collect")
    values = [_field(i, str(field)) if field else i for i in items]
    return {"action": action, "value": _aggregate(values, action), "count": len(items)}


def _op_summarize(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    group_by = str(inputs.get("groupBy") or "")
    field, action = inputs.get("field"), str(inputs.get("action") or "count")
    groups: dict[str, list[Any]] = {}
    for item in items:
        groups.setdefault(str(_field(item, group_by) if group_by else "all"), []).append(item)
    result = []
    for name, group in groups.items():
        values = [_field(i, str(field)) if field else i for i in group]
        result.append({"group": name, "value": _aggregate(values, action), "count": len(group)})
    return result


def _op_sort(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    field, order = inputs.get("field"), str(inputs.get("order") or "asc").lower()
    return sorted(items, key=lambda i: str(_field(i, str(field) if field else "")), reverse=order == "desc")


def _op_limit(inputs: dict[str, Any]) -> Any:
    try:
        count = max(0, int(inputs.get("count") or 10))
    except (TypeError, ValueError):
        count = 10
    return _items(inputs.get("items"))[:count]


def _op_remove_duplicates(inputs: dict[str, Any]) -> Any:
    items, field = _items(inputs.get("items")), inputs.get("field")
    seen: set[str] = set()
    out = []
    for item in items:
        key = str(_field(item, str(field)) if field else json.dumps(item, sort_keys=True, default=str))
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _op_rename_keys(inputs: dict[str, Any]) -> Any:
    items = _items(inputs.get("items"))
    mapping = _json_value(inputs.get("mapping") or {})
    if not isinstance(mapping, dict):
        raise BuiltinError("mapping must be an object {old: new}")
    return [
        {mapping.get(k, k): v for k, v in item.items()} if isinstance(item, dict) else item
        for item in items
    ]


def _op_split_out(inputs: dict[str, Any]) -> Any:
    items, field = _items(inputs.get("items")), str(inputs.get("field") or "")
    out: list[Any] = []
    for item in items:
        nested = _field(item, field)
        if isinstance(nested, list):
            for child in nested:
                out.append({**item, field: child} if isinstance(item, dict) else child)
        elif nested is not None:
            out.append(item)
    return out


def _op_date_time(inputs: dict[str, Any]) -> Any:
    action = str(inputs.get("action") or "now").lower()
    value = inputs.get("value")
    now = datetime.now(timezone.utc)
    if action == "now":
        return {"iso": now.isoformat(), "timestamp": now.timestamp(), "utc": True}
    if action == "parse":
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError as exc:
            raise BuiltinError(f"cannot parse datetime '{value}'") from exc
        return {"iso": parsed.isoformat(), "year": parsed.year, "month": parsed.month, "day": parsed.day}
    try:
        source = datetime.fromisoformat(str(value)) if value else now
    except ValueError as exc:
        raise BuiltinError(f"cannot parse datetime '{value}'") from exc
    return {"iso": source.isoformat(), "timestamp": source.timestamp(), "formatted": source.strftime("%Y-%m-%d %H:%M:%S")}


def _op_crypto(inputs: dict[str, Any]) -> Any:
    action = str(inputs.get("action") or "sha256").lower()
    value, secret = str(inputs.get("value") or ""), str(inputs.get("secret") or "")
    raw = value.encode("utf-8")
    if action in {"md5", "sha1", "sha256", "sha512"}:
        return {"action": action, "digest": getattr(hashlib, action)(raw).hexdigest()}
    if action == "hmac":
        return {"action": action, "digest": hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()}
    if action == "b64encode":
        return {"action": action, "text": base64.b64encode(raw).decode("ascii")}
    if action == "b64decode":
        try:
            return {"action": action, "text": base64.b64decode(value).decode("utf-8")}
        except Exception as exc:
            raise BuiltinError(f"invalid base64: {exc}") from exc
    raise BuiltinError(f"unknown crypto action '{action}'")


def _op_compression(inputs: dict[str, Any]) -> Any:
    action = str(inputs.get("action") or "compress").lower()
    value = str(inputs.get("value") or "")
    if action == "compress":
        return {"action": action, "data": base64.b64encode(zlib.compress(value.encode("utf-8"))).decode("ascii")}
    if action == "decompress":
        try:
            return {"action": action, "text": zlib.decompress(base64.b64decode(value)).decode("utf-8")}
        except Exception as exc:
            raise BuiltinError(f"invalid compressed data: {exc}") from exc
    raise BuiltinError(f"unknown compression action '{action}'")


def _op_convert_to_file(inputs: dict[str, Any]) -> Any:
    content = inputs.get("content")
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2, default=str)
    filename = str(inputs.get("filename") or "data.json")
    mime = "application/json" if filename.endswith(".json") else (
        "text/plain" if filename.endswith((".txt", ".md", ".csv")) else "application/octet-stream"
    )
    meta = file_store.put_file(text.encode("utf-8"), filename, mime)
    return {"url": meta["url"], "fileId": meta["id"], "filename": meta["filename"], "size": meta["size"]}


def _op_extract_from_file(inputs: dict[str, Any]) -> Any:
    url = str(inputs.get("url") or "")
    file_id = url.rsplit("/", 1)[-1]
    meta = file_store.get_file(file_id)
    if not meta:
        raise BuiltinError(f"file not found for url '{url}'")
    try:
        text = open(meta["path"], "r", encoding="utf-8").read()
    except OSError as exc:
        raise BuiltinError(f"cannot read file: {exc}") from exc
    parsed = None
    try:
        parsed = json.loads(text)
    except ValueError:
        pass
    return {"filename": meta["filename"], "text": text, "json": parsed, "url": meta["url"]}


def _op_html(inputs: dict[str, Any]) -> Any:
    action = str(inputs.get("action") or "to_text").lower()
    value = str(inputs.get("value") or "")
    if action in {"to_text", "strip_tags"}:
        return {"action": action, "text": html_lib.unescape(re.sub(r"<[^>]+>", " ", value)).strip()}
    if action == "extract_links":
        return {"action": action, "links": re.findall(r'href=["\']([^"\']+)', value)}
    raise BuiltinError(f"unknown html action '{action}'")


def _op_markdown(inputs: dict[str, Any]) -> Any:
    lines = str(inputs.get("value") or "").splitlines()
    out: list[str] = []
    in_list = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            out.append("<pre><code>" if not out or not out[-1].startswith("<pre") else "</code></pre>")
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            level = len(heading.group(1))
            out.append(f"<h{level}>{html_lib.escape(heading.group(2))}</h{level}>")
        elif stripped.startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{html_lib.escape(stripped[2:])}</li>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html_lib.escape(stripped))
            text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
            out.append(f"<p>{text}</p>" if text else "")
    if in_list:
        out.append("</ul>")
    return {"html": "\n".join(out)}


def _xml_to_dict(element: ET.Element) -> Any:
    children = list(element)
    if not children:
        return element.text or ""
    result: dict[str, Any] = {}
    for child in children:
        value = _xml_to_dict(child)
        if child.tag in result:
            if not isinstance(result[child.tag], list):
                result[child.tag] = [result[child.tag]]
            result[child.tag].append(value)
        else:
            result[child.tag] = value
    return result


def _op_xml(inputs: dict[str, Any]) -> Any:
    value = str(inputs.get("value") or "")
    try:
        root = ET.fromstring(value)
    except ET.ParseError as exc:
        raise BuiltinError(f"invalid XML: {exc}") from exc
    return {"tag": root.tag, "data": _xml_to_dict(root)}


def _http_sync(inputs: dict[str, Any]) -> Any:
    url = str(inputs.get("url") or "")
    if not url.startswith(("http://", "https://")):
        raise BuiltinError("url must start with http:// or https://")
    method = str(inputs.get("method") or "GET").upper()
    headers = _json_value(inputs.get("headers") or {})
    if not isinstance(headers, dict):
        headers = {}
    body = inputs.get("body")
    data = None
    if body not in (None, ""):
        data = (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers={str(k): str(v) for k, v in headers.items()}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read(2 * 1024 * 1024)
            status, reason = response.status, response.reason
    except urllib.error.HTTPError as exc:
        raw, status, reason = exc.read(2 * 1024 * 1024), exc.code, exc.reason
    except Exception as exc:
        raise BuiltinError(f"HTTP request failed: {exc}") from exc
    text = raw.decode("utf-8", errors="replace")
    parsed = None
    try:
        parsed = json.loads(text)
    except ValueError:
        pass
    return {"status": status, "reason": reason, "body": text, "json": parsed}


def _op_execution_data(inputs: dict[str, Any]) -> Any:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "keys": sorted(inputs.keys()),
        "inputs": inputs,
    }


OPS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "manual_trigger": lambda i: _trigger("manual_trigger", i),
    "webhook": lambda i: _trigger("webhook", i),
    "form_trigger": lambda i: _trigger("form_trigger", i),
    "if": _op_if,
    "switch": _op_switch,
    "filter": _op_filter,
    "merge": _op_merge,
    "split_in_batches": _op_split_in_batches,
    "stop_and_error": _op_stop_and_error,
    "compare_datasets": _op_compare_datasets,
    "edit_fields": _op_edit_fields,
    "aggregate": _op_aggregate,
    "summarize": _op_summarize,
    "sort": _op_sort,
    "limit": _op_limit,
    "remove_duplicates": _op_remove_duplicates,
    "rename_keys": _op_rename_keys,
    "split_out": _op_split_out,
    "date_time": _op_date_time,
    "crypto": _op_crypto,
    "compression": _op_compression,
    "convert_to_file": _op_convert_to_file,
    "extract_from_file": _op_extract_from_file,
    "html": _op_html,
    "markdown": _op_markdown,
    "xml": _op_xml,
    "execution_data": _op_execution_data,
    "noop": lambda i: i,
}


async def run_builtin(op: str | None, inputs: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """Dispatch a builtin node; returns (result, extras) like other node types."""
    key = op or ""
    if key == "wait":
        seconds = min(10.0, max(0.0, _num(inputs.get("seconds") if inputs.get("seconds") not in (None, "") else 1)))
        await asyncio.sleep(seconds)
        return {"waited": seconds}, {"builtinOp": key}
    if key == "http_request":
        return await asyncio.to_thread(_http_sync, inputs), {"builtinOp": key}
    handler = OPS.get(key)
    if handler is None:
        raise BuiltinError(f"unsupported builtin node op '{key}'")
    return handler(inputs), {"builtinOp": key}
