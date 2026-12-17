"""Portal name and URL anonymizer replacing outlet identifiers with <websites_name>."""

import json
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple


class PortalNameRedactor:
    """
    Replace Hungarian news portal names and URLs with <websites_name> to prevent bias.

    Arguments
    ---------
    aliases_path: Optional[Path]
        Optional path to portal_aliases.json configuration.
    """

    def __init__(self, aliases_path: Optional[Path] = None) -> None:
        base_dir = Path(__file__).resolve().parent
        path = aliases_path if aliases_path is not None else base_dir / "config" / "portal_aliases.json"
        config: Dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
        self._replacement = str(config.get("replacement_token", "<websites_name>"))
        self._patterns: List[re.Pattern[str]] = [
            re.compile(str(pattern), re.IGNORECASE)
            for pattern in (config.get("portal_patterns") or [])
        ]

    def redact(self, text: str) -> Tuple[str, int]:
        """
        Replace portal names and outlet URLs in text with the configured placeholder token.

        Arguments
        ---------
        text: str
            Input headline or body text.

        Returns
        -------
            Tuple of redacted string and number of replacements performed.
        """
        cleaned = text or ""
        replacements = 0
        for pattern in self._patterns:
            cleaned, count = pattern.subn(self._replacement, cleaned)
            replacements += count

        return cleaned, replacements
