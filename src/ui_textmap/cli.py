import argparse
from pathlib import Path

from . import scan_mobile_xml, scan_web, scan_window, write_map


def _handle(value):
    try:
        return int(value, 0)
    except ValueError as error:
        raise argparse.ArgumentTypeError("use a decimal HWND or 0x-prefixed hexadecimal HWND") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description="Map text from one interface screen to JSON.")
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
    for command in (web, windows, mobile):
        command.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "web":
            result = scan_web(args.target, wait_for=args.wait_for, channel=args.channel)
        elif args.command == "windows":
            result = scan_window(args.handle, title=args.title)
        else:
            result = scan_mobile_xml(args.xml.read_bytes(), platform=args.platform, screen=args.screen)
        write_map(result, args.output)
    except ImportError as error:
        parser.exit(1, f"Missing reader dependency. Install ui-textmap[{args.command}]. {error}\n")
    except Exception as error:
        parser.exit(1, f"{args.command} capture failed: {error}\n")
    print(f"{len(result['entries'])} text occurrences -> {args.output}")


if __name__ == "__main__":
    main()
