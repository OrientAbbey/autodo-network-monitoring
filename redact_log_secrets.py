#!/usr/bin/env python3
"""Rédaction non destructive des secrets dans un journal d'exécution.

Le fichier source n'est jamais modifié : une copie assainie est écrite à côté.
Usage : python redact_log_secrets.py [--source app_unified.log] [--output app_unified.log.redacted]
"""
import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATTERNS = (
    re.compile(r"(?i)(client[\s_-]*secret\s*[:=]\s*)\S+"),
    re.compile(r"(?i)(basic\s+auth(?:\s+header)?\s*[:=]\s*)(?:basic\s+)?\S+"),
    re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer|basic)\s+\S+"),
)
PLACEHOLDER = "<REDACTED>"


def redact(text: str) -> tuple[str, int]:
    """Retourne le texte assaini et le nombre de remplacements effectués."""
    total = 0
    for pattern in PATTERNS:
        text, count = pattern.subn(lambda m: m.group(1) + PLACEHOLDER, text)
        total += count
    return text, total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "app_unified.log")
    parser.add_argument("--output", type=Path, default=ROOT / "app_unified.log.redacted")
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("le fichier de sortie doit être différent du fichier source")
    text = args.source.read_text(encoding="utf-8", errors="replace")
    cleaned, count = redact(text)
    args.output.write_text(cleaned, encoding="utf-8")
    print(f"{count} secret(s) rédigé(s) dans {args.output} ; source inchangée : {args.source}")


if __name__ == "__main__":
    main()
