"""Command-line entry point. Each command group has its own module in this package."""

from gita.cli.parser import build_parser, main

__all__ = ["build_parser", "main"]
