import argparse
from importlib.metadata import PackageNotFoundError, version as _package_version
from pathlib import Path

from . import scan_mobile_xml, scan_source, scan_web, scan_window, write_map
from .sources import supported_languages

_EXTRA_DEPENDENCY_COMMANDS = {"web", "windows"}


def _get_version():
    try:
        return _package_version("ui-textmap")
    except PackageNotFoundError:
        return "0.1.0"


def _handle(value):
    try:
        return int(value, 0)
    except ValueError as error:
        raise argparse.ArgumentTypeError("use a decimal HWND or 0x-prefixed hexadecimal HWND") from error


def _format_supported_languages():
    return ", ".join(
        f"{lang} ({', '.join(exts)})"
        for lang, exts in supported_languages().items()
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Map text from an interface screen or source code to JSON."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"ui-textmap {_get_version()}",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("web", help="read a URL or HTML file")
    web.add_argument("target")
    web.add_argument("--wait-for", help="wait for a visible CSS selector")
    web.add_argument("--channel", choices=["chrome", "msedge"], help="use an installed browser")
    windows = commands.add_parser("windows", help="read one Windows window by HWND or title")
    window_target = windows.add_mutually_exclusive_group(required=True)
    window_target.add_argument("--handle", type=_handle, help="decimal or 0x-prefixed HWND")
    window_target.add_argument("--title", help="case-insensitive window title (or substring)")
    mobile = commands.add_parser("mobile", help="read an Appium native XML screen dump")
    mobile.add_argument("xml", type=Path)
    mobile.add_argument("--platform", choices=["android", "ios"], required=True)
    mobile.add_argument("--screen", help="screen name for this capture")
    source = commands.add_parser(
        "source",
        help="read static source files or directories",
        epilog=f"Supported languages: {_format_supported_languages()}",
    )
    source.add_argument("paths", nargs="*", type=Path, help="source files or directories")
    source.add_argument("--mode", choices=["ui", "all"], default="ui",
                        help="extract UI text only or all string literals")
    source.add_argument("--only", action="append", metavar="GLOB",
                        help="only scan files matching glob pattern (repeatable)")
    source.add_argument("--exclude", action="append", metavar="GLOB",
                        help="exclude files matching glob pattern (repeatable)")
    source.add_argument("--lang", metavar="LANG",
                        help="filter directory scan or force parser language (e.g. dart, ts, vue, kotlin, swift, python)")
    source.add_argument("--list-languages", action="store_true",
                        help="list supported source languages and file extensions, then exit")
    source.add_argument("-o", "--output", type=Path, help="output JSON path (required unless --list-languages)")
    for command in (web, windows, mobile):
        command.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args(argv)

    if args.command == "source":
        if args.list_languages:
            for lang, exts in supported_languages().items():
                print(f"{lang}: {', '.join(exts)}")
            return
        if not args.paths:
            parser.error("source requires at least one path unless --list-languages is specified")
        if args.output is None:
            parser.error("source requires -o/--output unless --list-languages is specified")

    try:
        if args.command == "web":
            result = scan_web(args.target, wait_for=args.wait_for, channel=args.channel)
        elif args.command == "windows":
            result = scan_window(args.handle, title=args.title)
        elif args.command == "mobile":
            result = scan_mobile_xml(args.xml.read_bytes(), platform=args.platform, screen=args.screen)
        else:
            result = scan_source(
                args.paths,
                mode=args.mode,
                only=args.only,
                exclude=args.exclude,
                lang=args.lang,
            )
        write_map(result, args.output)
    except ImportError as error:
        if args.command in _EXTRA_DEPENDENCY_COMMANDS:
            parser.exit(1, f"Missing reader dependency. Install ui-textmap[{args.command}]. {error}\n")
        parser.exit(1, f"{args.command} capture failed: {error}\n")
    except Exception as error:
        parser.exit(1, f"{args.command} capture failed: {error}\n")
    print(f"{len(result['entries'])} text occurrences -> {args.output}")


if __name__ == "__main__":
    main()
