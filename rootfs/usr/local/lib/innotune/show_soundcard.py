#!/usr/bin/python3
"""Discover InnoAmp USB audio cards and retain their logical zone numbers."""

from pathlib import Path
import re
import sys
import tempfile


SETTINGS = Path("/opt/innotune/settings")
SYS = Path("/sys")
PROC_ASOUND = Path("/proc/asound")
ZONES = tuple(range(1, 11))
CARD = re.compile(r"card([0-9]+)")
ALIAS = re.compile(r"sndc(0[1-9]|10)")
CARD_PATH = re.compile(r"/devices/[A-Za-z0-9_./:-]+/sound/card")
CODECS = {("08bb", "2902"), ("08bb", "29c2")}


def read_optional(path):
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return ""


def discover_cards(sysfs=SYS, proc_asound=PROC_ASOUND):
    cards = {}
    for link in (sysfs / "class/sound").glob("card[0-9]*"):
        match = CARD.fullmatch(link.name)
        if match is None:
            continue
        try:
            device = link.resolve(strict=True)
            alias = read_optional(device / "id")
            for ancestor in device.parents:
                vendor = read_optional(ancestor / "idVendor")
                product = read_optional(ancestor / "idProduct")
                if vendor and product:
                    break
            else:
                continue
            if (vendor.lower(), product.lower()) not in CODECS:
                stream = read_optional(proc_asound / link.name / "stream0")
                if "burr-brown" not in stream.lower():
                    continue
            path = "/" + device.relative_to(sysfs).as_posix().removesuffix(match[1])
            if CARD_PATH.fullmatch(path):
                cards[path] = alias
        except FileNotFoundError:
            # A device may disappear while its sysfs information is read.
            continue
    return cards


def read_mapping(path):
    existing = {}
    for line in read_optional(path).splitlines():
        name, sep, device = line.partition(";")
        match = ALIAS.fullmatch(name)
        if sep and match and CARD_PATH.fullmatch(device):
            existing[device] = int(match[1])
    return existing


def allocate_zones(cards, existing):
    assigned = {}
    occupied = set()
    reserved = set(existing.values())

    for path in sorted(cards):
        zone = existing.get(path)
        if zone is None:
            continue
        if zone in occupied:
            raise RuntimeError(f"Two connected USB paths are assigned to sndc{zone:02d}")
        assigned[path] = zone
        occupied.add(zone)

    for path, alias in sorted(cards.items()):
        if path in assigned:
            continue
        match = ALIAS.fullmatch(alias)
        if match and int(match[1]) not in reserved | occupied:
            zone = int(match[1])
            assigned[path] = zone
            occupied.add(zone)

    free = iter(zone for zone in ZONES if zone not in reserved | occupied)
    for path in sorted(cards.keys() - assigned.keys()):
        zone = next(free, None)
        if zone is None:
            raise RuntimeError(f"No free InnoAmp zone for {path}")
        assigned[path] = zone

    return assigned


def publish(path, value):
    if path.exists() and path.read_text() == value:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(value)
            file.close()
            temporary.chmod(0o644)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def main(argv):
    if len(argv) != 1 or argv[0] not in [str(number) for number in range(11)]:
        raise SystemExit("Usage: show_soundcard.py 0..10")
    try:
        existing = read_mapping(SETTINGS / "mapping.txt")
        assigned = allocate_zones(discover_cards(), existing)
    except (OSError, RuntimeError) as error:
        raise SystemExit(str(error))

    by_zone = sorted((zone, path) for path, zone in assigned.items())
    publish(SETTINGS / "mapping_current.txt",
            "".join(f"sndc{zone:02d};{path}\n" for zone, path in by_zone))
    present = set(assigned.values())
    flags = ["1" if zone in present else "" for zone in ZONES]
    publish(SETTINGS / "usb_dev.txt", "\n".join(flags) + "\n")
    requested = int(argv[0])
    print(";".join(flags) if requested == 0 else flags[requested - 1])


if __name__ == "__main__":
    main(sys.argv[1:])
