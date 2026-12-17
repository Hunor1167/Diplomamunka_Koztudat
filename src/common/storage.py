"""Local JSON and JSONL persistence helpers."""

import json
from pathlib import Path
from typing import Any, Dict, List

from common.constants import StorageDefaults


class JsonFileStore:
    """
    Read and write UTF-8 JSON and JSONL files on local disk.

    Arguments
    ---------
    encoding: str
        Character encoding used for file operations.
    """

    def __init__(self, encoding: str = StorageDefaults.Encoding) -> None:
        self._encoding = encoding

    def read_json(self, path: Path) -> Any:
        """
        Load and deserialize a JSON file from disk.

        Arguments
        ---------
        path: Path
            Path to the JSON file.

        Returns
        -------
            Parsed JSON value.
        """
        return json.loads(path.read_text(encoding=self._encoding))

    def write_json(self, path: Path, payload: Any, indent: int = 2) -> Path:
        """
        Serialize a value to formatted JSON on disk, creating parent directories.

        Arguments
        ---------
        path: Path
            Destination JSON file path.
        payload: Any
            JSON-serializable value.
        indent: int
            Indentation width for pretty formatting.

        Returns
        -------
            Written file path.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, ensure_ascii=False, indent=indent, default=str)
        path.write_text(f"{serialized}\n", encoding=self._encoding)

        return path

    def read_jsonl(self, path: Path) -> List[Dict[str, Any]]:
        """
        Load newline-delimited JSON objects from disk.

        Arguments
        ---------
        path: Path
            Path to the JSONL file.

        Returns
        -------
            List of parsed JSON object dictionaries.
        """
        rows: List[Dict[str, Any]] = []
        for raw_line in path.read_text(encoding=self._encoding).splitlines():
            if line := raw_line.strip():
                rows.append(json.loads(line))

        return rows

    def write_jsonl(self, path: Path, rows: List[Dict[str, Any]]) -> Path:
        """
        Write a list of dictionaries as newline-delimited JSON.

        Arguments
        ---------
        path: Path
            Destination JSONL file path.
        rows: List[Dict[str, Any]]
            List of dictionaries to serialize.

        Returns
        -------
            Written file path.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(row, ensure_ascii=False, default=str) for row in rows]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding=self._encoding)

        return path
