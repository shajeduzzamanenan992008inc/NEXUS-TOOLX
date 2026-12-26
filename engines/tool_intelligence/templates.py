"""Deterministic offline tool templates used by the local generator.

Every template is pure, sandbox-compatible Python (only allow-listed stdlib
modules), returns a JSON object and ships with independent test cases derived
from the specification rather than from any producer's claims.
"""

from __future__ import annotations

from typing import Any

from core.types import TOOL_CATEGORIES


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or list(properties.keys()),
        "additionalProperties": False,
    }


_OBJ_SCHEMA = {"type": "object"}

TEMPLATES: list[dict[str, Any]] = [
    {
        "name": "word_frequency",
        "category": "productivity",
        "keywords": ("word frequency", "word_frequenc", "frequency count", "count words", "word count", "top words", "word frequencies", "term frequency"),
        "matching": ("frequency", "word"),
        "description": "Counts word frequencies in text and returns the most common words deterministically.",
        "input_schema": _schema(
            {
                "text": {"type": "string"},
                "top_n": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            required=["text"],
        ),
        "output_schema": _schema(
            {
                "total_words": {"type": "integer"},
                "unique_words": {"type": "integer"},
                "top": {"type": "array"},
            }
        ),
        "source_code": (
            '"""Count word frequencies in a text."""\n'
            "from typing import Any\n"
            "import re\n"
            "from collections import Counter\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return total/unique word counts and the most common words."""\n'
            '    text = str(params.get("text") or "")\n'
            '    top_n = int(params.get("top_n") or 10)\n'
            "    top_n = max(1, min(top_n, 100))\n"
            '    words = re.findall(r"[a-z0-9]+", text.lower())\n'
            "    counts = Counter(words)\n"
            "    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:top_n]\n"
            "    return {\n"
            '        "total_words": len(words),\n'
            '        "unique_words": len(counts),\n'
            '        "top": [{"word": word, "count": count} for word, count in ordered],\n'
            "    }\n"
        ),
        "test_cases": [
            {
                "name": "frequent_words",
                "input": {"text": "the quick brown fox the lazy dog the fox", "top_n": 2},
                "expect_keys": ["total_words", "unique_words", "top"],
                "expect_equals": {
                    "total_words": 9,
                    "unique_words": 6,
                    "top": [{"word": "the", "count": 3}, {"word": "fox", "count": 2}],
                },
            },
            {
                "name": "empty_text",
                "input": {"text": ""},
                "expect_keys": ["total_words", "unique_words", "top"],
                "expect_equals": {"total_words": 0, "unique_words": 0, "top": []},
            },
        ],
        "tags": ["text", "frequency", "generated"],
    },
    {
        "name": "text_metrics",
        "category": "productivity",
        "keywords": ("text metrics", "character count", "text analysis", "text statistics", "string metrics", "count characters", "count lines", "text_metrics"),
        "matching": ("text", "metrics"),
        "description": "Computes character, word, line and sentence counts for a text value.",
        "input_schema": _schema({"text": {"type": "string"}}),
        "output_schema": _schema(
            {
                "characters": {"type": "integer"},
                "words": {"type": "integer"},
                "lines": {"type": "integer"},
                "sentences": {"type": "integer"},
            }
        ),
        "source_code": (
            '"""Compute deterministic text metrics."""\n'
            "from typing import Any\n"
            "import re\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return character, word, line and sentence counts."""\n'
            '    text = str(params.get("text") or "")\n'
            '    sentences = [part for part in re.split(r"[.!?]+", text) if part.strip()]\n'
            "    return {\n"
            '        "characters": len(text),\n'
            '        "words": len(text.split()),\n'
            '        "lines": len(text.splitlines()),\n'
            '        "sentences": len(sentences),\n'
            "    }\n"
        ),
        "test_cases": [
            {
                "name": "simple_text",
                "input": {"text": "hello world"},
                "expect_keys": ["characters", "words", "lines", "sentences"],
                "expect_equals": {"characters": 11, "words": 2, "lines": 1, "sentences": 1},
            },
            {
                "name": "two_sentences",
                "input": {"text": "Hello world. Second line!"},
                "expect_keys": ["characters", "words", "lines", "sentences"],
                "expect_equals": {"characters": 25, "words": 4, "lines": 1, "sentences": 2},
            },
            {
                "name": "empty_text",
                "input": {"text": ""},
                "expect_keys": ["characters", "words", "lines", "sentences"],
                "expect_equals": {"characters": 0, "words": 0, "lines": 0, "sentences": 0},
            },
        ],
        "tags": ["text", "metrics", "generated"],
    },
    {
        "name": "digest_hash",
        "category": "defensive_cybersecurity",
        "keywords": ("hash", "digest", "sha256", "checksum", "sha1", "md5", "fingerprint"),
        "matching": ("hash", "digest"),
        "description": "Computes a cryptographic digest (sha256, sha1 or md5) of text input.",
        "input_schema": _schema(
            {
                "text": {"type": "string"},
                "algorithm": {"type": "string", "enum": ["sha256", "sha1", "md5"]},
            },
            required=["text"],
        ),
        "output_schema": _schema(
            {"algorithm": {"type": "string"}, "digest": {"type": "string"}, "length": {"type": "integer"}}
        ),
        "source_code": (
            '"""Compute deterministic cryptographic digests."""\n'
            "from typing import Any\n"
            "import hashlib\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return the requested digest and its hex length."""\n'
            '    text = str(params.get("text") or "")\n'
            '    algorithm = str(params.get("algorithm") or "sha256").lower()\n'
            '    data = text.encode("utf-8")\n'
            '    if algorithm == "md5":\n'
            "        digest = hashlib.md5(data).hexdigest()\n"
            '    elif algorithm == "sha1":\n'
            "        digest = hashlib.sha1(data).hexdigest()\n"
            "    else:\n"
            '        algorithm = "sha256"\n'
            "        digest = hashlib.sha256(data).hexdigest()\n"
            '    return {"algorithm": algorithm, "digest": digest, "length": len(digest)}\n'
        ),
        "test_cases": [
            {
                "name": "sha256_hello",
                "input": {"text": "hello"},
                "expect_keys": ["algorithm", "digest", "length"],
                "expect_equals": {
                    "algorithm": "sha256",
                    "digest": "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
                    "length": 64,
                },
            },
            {
                "name": "md5_hello",
                "input": {"text": "hello", "algorithm": "md5"},
                "expect_keys": ["digest"],
                "expect_equals": {"algorithm": "md5", "digest": "5d41402abc4b2a76b9719d911017c592"},
            },
        ],
        "tags": ["security", "hash", "generated"],
    },
    {
        "name": "list_statistics",
        "category": "mathematics",
        "keywords": ("list statistics", "statistics", "average", "mean", "median", "standard deviation", "list stats", "summary statistics", "list_statistics"),
        "matching": ("statistics", "numbers"),
        "description": "Computes count, sum, mean, median, min and max for a numeric list.",
        "input_schema": _schema({"numbers": {"type": "array", "items": {"type": "number"}}}),
        "output_schema": _schema(
            {
                "count": {"type": "integer"},
                "sum": {"type": "number"},
                "mean": {"type": "number"},
                "median": {"type": "number"},
                "min": {"type": "number"},
                "max": {"type": "number"},
            }
        ),
        "source_code": (
            '"""Compute summary statistics for numeric lists."""\n'
            "from typing import Any\n"
            "import statistics\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return count, sum, mean, median, min and max of numbers."""\n'
            '    raw = params.get("numbers") or []\n'
            "    numbers = [float(value) for value in raw]\n"
            "    if not numbers:\n"
            '        return {"count": 0, "sum": 0.0, "mean": 0.0, "median": 0.0, "min": 0.0, "max": 0.0}\n'
            "    return {\n"
            '        "count": len(numbers),\n'
            '        "sum": sum(numbers),\n'
            '        "mean": statistics.fmean(numbers),\n'
            '        "median": statistics.median(numbers),\n'
            '        "min": min(numbers),\n'
            '        "max": max(numbers),\n'
            "    }\n"
        ),
        "test_cases": [
            {
                "name": "four_numbers",
                "input": {"numbers": [1, 2, 3, 4]},
                "expect_keys": ["count", "sum", "mean", "median", "min", "max"],
                "expect_equals": {"count": 4, "sum": 10.0, "mean": 2.5, "median": 2.5, "min": 1.0, "max": 4.0},
            },
            {
                "name": "single_value",
                "input": {"numbers": [5]},
                "expect_keys": ["count", "mean"],
                "expect_equals": {"count": 1, "sum": 5.0, "mean": 5.0, "median": 5.0, "min": 5.0, "max": 5.0},
            },
        ],
        "tags": ["math", "statistics", "generated"],
    },
    {
        "name": "math_calculator",
        "category": "mathematics",
        "keywords": ("calculator", "arithmetic", "calculate", "add numbers", "sum numbers", "multiply", "basic math", "math operations", "math_calculator"),
        "matching": ("math", "calculator"),
        "description": "Performs basic arithmetic operations over a list of numbers with safe division.",
        "input_schema": _schema(
            {
                "operation": {"type": "string", "enum": ["add", "subtract", "multiply", "divide", "sum", "mean"]},
                "numbers": {"type": "array", "items": {"type": "number"}},
            },
            required=["operation", "numbers"],
        ),
        "output_schema": _schema({"operation": {"type": "string"}, "result": {"type": "number"}}),
        "source_code": (
            '"""Safe basic arithmetic over numeric lists."""\n'
            "from typing import Any\n"
            "import statistics\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Apply add/subtract/multiply/divide/sum/mean to numbers."""\n'
            '    operation = str(params.get("operation") or "sum").lower()\n'
            '    numbers = [float(value) for value in (params.get("numbers") or [])]\n'
            "    if not numbers:\n"
            '        return {"operation": operation, "result": 0.0}\n'
            '    if operation == "multiply":\n'
            "        result = 1.0\n"
            "        for number in numbers:\n"
            "            result *= number\n"
            '    elif operation == "divide":\n'
            "        result = numbers[0]\n"
            "        for number in numbers[1:]:\n"
            '            if number == 0:\n'
            '                raise ValueError("Division by zero is not allowed.")\n'
            "            result /= number\n"
            '    elif operation == "subtract":\n'
            "        result = numbers[0]\n"
            "        for number in numbers[1:]:\n"
            "            result -= number\n"
            '    elif operation == "mean":\n'
            "        result = statistics.fmean(numbers)\n"
            '    elif operation == "add":\n'
            "        result = sum(numbers)\n"
            "    else:\n"
            '        operation = "sum"\n'
            "        result = sum(numbers)\n"
            '    return {"operation": operation, "result": result}\n'
        ),
        "test_cases": [
            {
                "name": "add_three",
                "input": {"operation": "add", "numbers": [2, 3, 5]},
                "expect_keys": ["operation", "result"],
                "expect_equals": {"operation": "add", "result": 10.0},
            },
            {
                "name": "multiply_two",
                "input": {"operation": "multiply", "numbers": [4, 2.5]},
                "expect_keys": ["result"],
                "expect_equals": {"operation": "multiply", "result": 10.0},
            },
            {
                "name": "mean_three",
                "input": {"operation": "mean", "numbers": [2, 4, 6]},
                "expect_keys": ["result"],
                "expect_equals": {"operation": "mean", "result": 4.0},
            },
        ],
        "tags": ["math", "calculator", "generated"],
    },
    {
        "name": "json_project",
        "category": "productivity",
        "keywords": ("json", "project fields", "select keys", "pick keys", "json keys", "filter json", "extract keys", "json_project"),
        "matching": ("json", "keys"),
        "description": "Projects selected keys from a JSON object deterministically.",
        "input_schema": _schema(
            {
                "data": {"type": "object"},
                "keys": {"type": "array", "items": {"type": "string"}},
            },
            required=["data", "keys"],
        ),
        "output_schema": _schema({"result": {"type": "object"}, "selected_count": {"type": "integer"}}),
        "source_code": (
            '"""Project selected keys from a JSON object."""\n'
            "from typing import Any\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return only the requested keys that exist in data."""\n'
            '    data = params.get("data") or {}\n'
            '    keys = params.get("keys") or []\n'
            "    if not isinstance(data, dict):\n"
            '        raise ValueError("data must be an object")\n'
            "    selected = {str(key): data[key] for key in keys if str(key) in data}\n"
            '    return {"result": selected, "selected_count": len(selected)}\n'
        ),
        "test_cases": [
            {
                "name": "select_two_keys",
                "input": {"data": {"a": 1, "b": 2, "c": 3}, "keys": ["a", "c", "missing"]},
                "expect_keys": ["result", "selected_count"],
                "expect_equals": {"result": {"a": 1, "c": 3}, "selected_count": 2},
            },
            {
                "name": "empty_keys",
                "input": {"data": {"a": 1}, "keys": []},
                "expect_keys": ["result", "selected_count"],
                "expect_equals": {"result": {}, "selected_count": 0},
            },
        ],
        "tags": ["json", "transform", "generated"],
    },
    {
        "name": "regex_extract",
        "category": "productivity",
        "keywords": ("regex", "regular expression", "extract pattern", "extract matches", "pattern matches", "find pattern", "regex_extract"),
        "matching": ("regex", "pattern"),
        "description": "Extracts all non-overlapping regex matches from text with a bounded pattern length.",
        "input_schema": _schema(
            {"text": {"type": "string"}, "pattern": {"type": "string", "minLength": 1, "maxLength": 500}},
            required=["text", "pattern"],
        ),
        "output_schema": _schema({"matches": {"type": "array"}, "count": {"type": "integer"}}),
        "source_code": (
            '"""Extract regex matches from text."""\n'
            "from typing import Any\n"
            "import re\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return all regex matches and their count."""\n'
            '    text = str(params.get("text") or "")\n'
            '    pattern = str(params.get("pattern") or "")\n'
            "    if not pattern:\n"
            '        raise ValueError("pattern is required")\n'
            "    if len(pattern) > 500:\n"
            '        raise ValueError("pattern is too long")\n'
            "    matches = [str(match) for match in re.findall(pattern, text)[:1000]]\n"
            '    return {"matches": matches, "count": len(matches)}\n'
        ),
        "test_cases": [
            {
                "name": "digits",
                "input": {"text": "a1b22c333", "pattern": r"\d+"},
                "expect_keys": ["matches", "count"],
                "expect_equals": {"matches": ["1", "22", "333"], "count": 3},
            },
            {
                "name": "no_match",
                "input": {"text": "abc", "pattern": r"\d+"},
                "expect_keys": ["matches", "count"],
                "expect_equals": {"matches": [], "count": 0},
            },
        ],
        "tags": ["regex", "text", "generated"],
    },
    {
        "name": "csv_parse",
        "category": "file_processing",
        "keywords": ("csv", "parse csv", "csv rows", "csv to json", "csv_parse", "delimited"),
        "matching": ("csv", "rows"),
        "description": "Parses CSV text with a header row into JSON objects using a configurable delimiter.",
        "input_schema": _schema(
            {
                "text": {"type": "string"},
                "delimiter": {"type": "string", "minLength": 1, "maxLength": 1},
            },
            required=["text"],
        ),
        "output_schema": _schema(
            {"columns": {"type": "array"}, "rows": {"type": "array"}, "row_count": {"type": "integer"}}
        ),
        "source_code": (
            '"""Parse CSV text into rows of objects."""\n'
            "from typing import Any\n"
            "import csv\n"
            "import io\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return columns, rows and row count for CSV text."""\n'
            '    text = str(params.get("text") or "")\n'
            '    delimiter = str(params.get("delimiter") or ",")[:1]\n'
            "    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)\n"
            "    columns = [str(name) for name in (reader.fieldnames or [])]\n"
            "    rows = [dict(row) for row in reader][:5000]\n"
            '    return {"columns": columns, "rows": rows, "row_count": len(rows)}\n'
        ),
        "test_cases": [
            {
                "name": "two_rows",
                "input": {"text": "name,age\nAlice,30\nBob,25\n"},
                "expect_keys": ["columns", "rows", "row_count"],
                "expect_equals": {
                    "columns": ["name", "age"],
                    "rows": [{"name": "Alice", "age": "30"}, {"name": "Bob", "age": "25"}],
                    "row_count": 2,
                },
            },
            {
                "name": "csv_header_only",
                "input": {"text": "a,b\n"},
                "expect_keys": ["columns", "rows", "row_count"],
                "expect_equals": {"columns": ["a", "b"], "rows": [], "row_count": 0},
            },
        ],
        "tags": ["csv", "file", "generated"],
    },
    {
        "name": "text_replace",
        "category": "productivity",
        "keywords": ("replace text", "search and replace", "substitute", "string replace", "text_replace", "replace string"),
        "matching": ("replace", "text"),
        "description": "Replaces literal occurrences of text and reports the replacement count.",
        "input_schema": _schema(
            {"text": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}},
            required=["text", "old"],
        ),
        "output_schema": _schema({"result": {"type": "string"}, "replacements": {"type": "integer"}}),
        "source_code": (
            '"""Replace literal text occurrences."""\n'
            "from typing import Any\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return replaced text and the number of replacements performed."""\n'
            '    text = str(params.get("text") or "")\n'
            '    old = str(params.get("old") or "")\n'
            '    new = str(params.get("new") or "")\n'
            "    if not old:\n"
            '        return {"result": text, "replacements": 0}\n'
            "    count = text.count(old)\n"
            '    return {"result": text.replace(old, new), "replacements": count}\n'
        ),
        "test_cases": [
            {
                "name": "replace_dashes",
                "input": {"text": "a-b-a", "old": "-", "new": "_"},
                "expect_keys": ["result", "replacements"],
                "expect_equals": {"result": "a_b_a", "replacements": 2},
            },
            {
                "name": "empty_old",
                "input": {"text": "abc", "old": "", "new": "x"},
                "expect_keys": ["result", "replacements"],
                "expect_equals": {"result": "abc", "replacements": 0},
            },
        ],
        "tags": ["text", "replace", "generated"],
    },
    {
        "name": "slugify_text",
        "category": "productivity",
        "keywords": ("slug", "slugify", "url slug", "url safe", "slugify_text", "url friendly"),
        "matching": ("slug", "url"),
        "description": "Converts text into a lowercase URL-safe slug.",
        "input_schema": _schema({"text": {"type": "string"}}),
        "output_schema": _schema({"slug": {"type": "string"}}),
        "source_code": (
            '"""Create URL-safe slugs from text."""\n'
            "from typing import Any\n"
            "import re\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return a lowercase hyphen-separated slug."""\n'
            '    text = str(params.get("text") or "").lower()\n'
            '    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")\n'
            '    return {"slug": slug[:200]}\n'
        ),
        "test_cases": [
            {
                "name": "title_slug",
                "input": {"text": "Hello, World! 2026"},
                "expect_keys": ["slug"],
                "expect_equals": {"slug": "hello-world-2026"},
            },
            {
                "name": "symbols",
                "input": {"text": "  A__B  "},
                "expect_keys": ["slug"],
                "expect_equals": {"slug": "a-b"},
            },
        ],
        "tags": ["slug", "text", "generated"],
    },
    {
        "name": "base64_codec",
        "category": "file_processing",
        "keywords": ("base64", "encode base64", "decode base64", "base64 codec", "base64_codec"),
        "matching": ("base64", "encode"),
        "description": "Encodes or decodes UTF-8 text using Base64.",
        "input_schema": _schema(
            {
                "text": {"type": "string"},
                "mode": {"type": "string", "enum": ["encode", "decode"]},
            },
            required=["text"],
        ),
        "output_schema": _schema({"mode": {"type": "string"}, "result": {"type": "string"}}),
        "source_code": (
            '"""Encode or decode Base64 UTF-8 text."""\n'
            "from typing import Any\n"
            "import base64\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return the encoded or decoded string."""\n'
            '    text = str(params.get("text") or "")\n'
            '    mode = str(params.get("mode") or "encode").lower()\n'
            '    if mode == "decode":\n'
            '        result = base64.b64decode(text.encode("utf-8"), validate=True).decode("utf-8")\n'
            '        return {"mode": "decode", "result": result}\n'
            '    result = base64.b64encode(text.encode("utf-8")).decode("ascii")\n'
            '    return {"mode": "encode", "result": result}\n'
        ),
        "test_cases": [
            {
                "name": "encode_hello",
                "input": {"text": "hello", "mode": "encode"},
                "expect_keys": ["mode", "result"],
                "expect_equals": {"mode": "encode", "result": "aGVsbG8="},
            },
            {
                "name": "decode_hello",
                "input": {"text": "aGVsbG8=", "mode": "decode"},
                "expect_keys": ["mode", "result"],
                "expect_equals": {"mode": "decode", "result": "hello"},
            },
        ],
        "tags": ["base64", "encoding", "generated"],
    },
    {
        "name": "date_diff",
        "category": "productivity",
        "keywords": ("date difference", "days between", "date diff", "date arithmetic", "date_diff", "date range"),
        "matching": ("date", "days"),
        "description": "Computes the signed and absolute day difference between two ISO dates.",
        "input_schema": _schema(
            {"start_date": {"type": "string"}, "end_date": {"type": "string"}},
            required=["start_date", "end_date"],
        ),
        "output_schema": _schema({"days": {"type": "integer"}, "abs_days": {"type": "integer"}}),
        "source_code": (
            '"""Compute day differences between ISO dates."""\n'
            "from typing import Any\n"
            "from datetime import date\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return signed and absolute days between two YYYY-MM-DD dates."""\n'
            '    start = date.fromisoformat(str(params.get("start_date")))\n'
            '    end = date.fromisoformat(str(params.get("end_date")))\n'
            "    days = (end - start).days\n"
            '    return {"days": days, "abs_days": abs(days)}\n'
        ),
        "test_cases": [
            {
                "name": "ten_days",
                "input": {"start_date": "2026-01-01", "end_date": "2026-01-11"},
                "expect_keys": ["days", "abs_days"],
                "expect_equals": {"days": 10, "abs_days": 10},
            },
            {
                "name": "negative_days",
                "input": {"start_date": "2026-01-11", "end_date": "2026-01-01"},
                "expect_keys": ["days", "abs_days"],
                "expect_equals": {"days": -10, "abs_days": 10},
            },
        ],
        "tags": ["date", "datetime", "generated"],
    },
    {
        "name": "text_diff",
        "category": "productivity",
        "keywords": ("text diff", "compare text", "text difference", "similarity", "diff text", "text_diff"),
        "matching": ("diff", "compare"),
        "description": "Compares two texts and returns equality and a similarity ratio.",
        "input_schema": _schema({"left": {"type": "string"}, "right": {"type": "string"}}, required=["left", "right"]),
        "output_schema": _schema({"equal": {"type": "boolean"}, "ratio": {"type": "number"}}),
        "source_code": (
            '"""Compare two text values with difflib."""\n'
            "from typing import Any\n"
            "import difflib\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Return equality and a rounded similarity ratio."""\n'
            '    left = str(params.get("left") or "")\n'
            '    right = str(params.get("right") or "")\n'
            "    ratio = difflib.SequenceMatcher(None, left, right).ratio()\n"
            '    return {"equal": left == right, "ratio": round(ratio, 4)}\n'
        ),
        "test_cases": [
            {
                "name": "equal_text",
                "input": {"left": "abc", "right": "abc"},
                "expect_keys": ["equal", "ratio"],
                "expect_equals": {"equal": True, "ratio": 1.0},
            },
            {
                "name": "different_text",
                "input": {"left": "abc", "right": "xyz"},
                "expect_keys": ["equal", "ratio"],
                "expect_equals": {"equal": False, "ratio": 0.0},
            },
        ],
        "tags": ["text", "diff", "generated"],
    },
    {
        "name": "echo_params",
        "category": "custom_ai_tools",
        "keywords": ("echo", "passthrough", "pass through", "identity", "return params", "reflect", "echo_params"),
        "matching": ("echo", "params"),
        "description": "Returns the supplied parameters unchanged with a sorted key list.",
        "input_schema": {"type": "object", "additionalProperties": True},
        "output_schema": _schema({"result": {"type": "object"}, "keys": {"type": "array"}}),
        "source_code": (
            '"""Return parameters unchanged with sorted keys."""\n'
            "from typing import Any\n"
            "\n"
            "\n"
            "def run(params: dict[str, Any]) -> dict[str, Any]:\n"
            '    """Echo the input parameters and their sorted keys."""\n'
            "    data = dict(params or {})\n"
            '    return {"result": data, "keys": sorted(str(key) for key in data.keys())}\n'
        ),
        "test_cases": [
            {
                "name": "echo_object",
                "input": {"x": 1, "y": "z"},
                "expect_keys": ["result", "keys"],
                "expect_equals": {"result": {"x": 1, "y": "z"}, "keys": ["x", "y"]},
            }
        ],
        "tags": ["echo", "custom", "generated"],
    },
]

_TEMPLATES_BY_NAME = {template["name"]: template for template in TEMPLATES}


def get_template(name: str) -> dict[str, Any] | None:
    template = _TEMPLATES_BY_NAME.get(name)
    return dict(template) if template else None


def rank_templates(capability: str, objective: str = "", category: str | None = None) -> list[tuple[float, dict[str, Any]]]:
    """Rank deterministic templates by keyword/semantic match to capability text."""
    haystack = f"{capability} {objective}".lower().replace("-", " ")
    words = set(haystack.replace("_", " ").split())
    scored: list[tuple[float, dict[str, Any]]] = []
    for template in TEMPLATES:
        score = 0.0
        if template["name"].replace("_", " ") in haystack or template["name"] in haystack:
            score += 5.0
        for keyword in template["keywords"]:
            kw = keyword.lower().replace("_", " ")
            if kw in haystack:
                score += 2.5 if " " in kw else 1.2
        matched = sum(1 for token in template["matching"] if token in words or token in haystack)
        if matched == len(template["matching"]):
            score += 2.0
        elif matched:
            score += 0.6 * matched
        if category and template["category"] == category:
            score += 1.5
        if score > 0:
            scored.append((round(score, 3), template))
    scored.sort(key=lambda item: (-item[0], item[1]["name"]))
    return scored


def build_template_plan(
    template: dict[str, Any],
    *,
    capability: str,
    objective: str = "",
    category: str | None = None,
    variant: int = 1,
) -> dict[str, Any]:
    """Create a concrete candidate plan from a template (variant alters comments only)."""
    description = template["description"]
    if objective:
        description = f"{template['description']} Capability: {capability}. Objective: {objective[:240]}"
    source = template["source_code"]
    if variant > 1:
        source = f'"""Variant {variant} generated from deterministic template {template["name"]}."""\n' + source
    chosen_category = category if category in TOOL_CATEGORIES else template["category"]
    return {
        "template": template["name"],
        "strategy": "spec_template" if variant == 1 else "template_variant",
        "variant": variant,
        "description": description[:2000],
        "category": chosen_category,
        "source_code": source,
        "input_schema": template["input_schema"],
        "output_schema": template["output_schema"],
        "test_cases": template["test_cases"],
        "unit_tests": template["test_cases"],
        "tags": list(template["tags"]),
        "decisions": {
            "template": template["name"],
            "variant": variant,
            "template_score": None,
            "capability": capability,
        },
    }
