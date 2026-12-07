"""Capture interface text from an individual screen or source file."""
from .mobile import scan_mobile, scan_mobile_xml
from .source import scan_source, scan_source_file
from .web import scan_page, scan_web
from .windows import scan_window
from .mapping import write_map

__author__ = "Ke"

__all__ = [
    "scan_mobile",
    "scan_mobile_xml",
    "scan_page",
    "scan_source",
    "scan_source_file",
    "scan_web",
    "scan_window",
    "write_map",
]
