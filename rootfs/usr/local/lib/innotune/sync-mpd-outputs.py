#!/usr/bin/env python3
"""Keep MPD's InnoTune outputs in sync with the generated ALSA devices."""

import argparse
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile


DEVICE = re.compile(r"mpd(li|re)?(0[1-9]|10)")
ALSA_ALIAS = re.compile(r'^[ \t]*(pcm|ctl)\.(?:"([a-z0-9]+)"|([a-z0-9]+))(?=[ \t.{])', re.M)
OUTPUT_START = re.compile(r"audio_output\s+\{\s*(?:#.*)?")
OUTPUT_END = re.compile(r"\}\s*(?:#.*)?")
OUTPUT_OPTIONS = {"type", "name", "device", "mixer_type", "mixer_device", "mixer_control", "enabled"}
NO_ZONES = "InnoTune (keine Audiozonen)"


def output_fields(device):
    side, zone = DEVICE.fullmatch(device).groups()
    label = {None: "", "li": " left", "re": " right"}[side]
    return {
        "type": "alsa",
        "name": f"Soundcard {zone}{label}",
        "device": device,
        "mixer_type": "hardware",
        "mixer_device": device,
        "mixer_control": f"mpd{side or ''}_{zone}",
    }


def alsa_outputs(alsa):
    aliases = {"pcm": set(), "ctl": set()}
    for kind, quoted, bare in ALSA_ALIAS.findall(alsa):
        alias = quoted or bare
        if DEVICE.fullmatch(alias):
            aliases[kind].add(alias)
    # The templates publish controls for both modes even when only one mode
    # has playback PCM devices.
    if aliases["pcm"] - aliases["ctl"]:
        raise ValueError("Missing matching ALSA control aliases")

    outputs = {}
    for zone in range(1, 11):
        number = f"{zone:02d}"
        possible = [f"mpd{side}{number}" for side in ("", "li", "re")]
        present = [device for device in possible if device in aliases["pcm"]]
        if present not in ([], possible[:1], possible[1:]):
            raise ValueError(f"Incomplete or mixed ALSA routing for Soundcard {number}")
        for device in present:
            outputs[device] = output_fields(device)
    return outputs


def split_config(config):
    """Return individual lines and complete audio_output blocks unchanged."""
    lines = iter(config.splitlines(keepends=True))
    for line in lines:
        if not OUTPUT_START.fullmatch(line.strip()):
            yield line, None
            continue
        block = [line]
        options = {}
        for line in lines:
            block.append(line)
            if OUTPUT_END.fullmatch(line.strip()):
                yield "".join(block), options
                break
            fields = shlex.split(line, comments=True)
            if fields:
                if len(fields) != 2 or fields[0] in options:
                    raise ValueError("Cannot parse an audio_output block safely")
                options[fields[0]] = fields[1]
        else:
            raise ValueError("Unclosed audio_output block")


def is_innotune_output(options):
    device = options.get("device", "")
    if not DEVICE.fullmatch(device):
        return False
    expected = output_fields(device)
    if options.get("mixer_type") == "alsa":
        expected["mixer_type"] = "alsa"
    return all(options.get(key) == value for key, value in expected.items())


def render_output(options, newline):
    lines = ["audio_output {"]
    lines.extend(f'    {key:<13} "{value}"' for key, value in options.items())
    lines.append("}")
    return newline.join(lines) + newline


def sync_outputs(config, alsa):
    pending = alsa_outputs(alsa)
    names = {fields["name"] for fields in pending.values()}
    fallback = {"type": "null", "name": NO_ZONES, "enabled": "no", "always_off": "yes"}
    newline = "\r\n" if "\r\n" in config else "\n"
    segments = []
    seen = set()
    has_output = False
    removed = []

    for content, options in split_config(config):
        if options is None:
            segments.append(content)
            continue
        if options == fallback:
            continue
        device = options.get("device", "")
        if is_innotune_output(options):
            if device in seen:
                raise ValueError(f"Duplicate configuration for {device}")
            seen.add(device)
            if device not in pending:
                if options.keys() - OUTPUT_OPTIONS:
                    raise ValueError(f"Obsolete {device} output contains custom options")
                removed.append(device)
                continue
            if options["mixer_type"] == "alsa":
                # Legacy MPD used 'alsa' to select the hardware mixer.
                content = re.sub(r'(^[ \t]*mixer_type[ \t]+)("alsa"|alsa)(?=[ \t\r\n#]|$)',
                                 r'\1"hardware"', content, count=1, flags=re.M)
            del pending[device]
        elif options.get("name") in names or options.get("name") == NO_ZONES:
            raise ValueError("An existing custom output conflicts with an InnoTune output name")
        has_output = True
        segments.append(content)

    added = []
    for device, options in pending.items():
        added.append(device)
        segments.append(render_output(options, newline))
    if not has_output and not pending:
        # Without a configured output MPD probes the system default sound card.
        segments.append(render_output(fallback, newline))

    # Ensure a preceding line lacking a newline cannot absorb an appended block.
    output = "".join(segment if segment.endswith(("\n", "\r")) else segment + newline
                     for segment in segments[:-1])
    return output + (segments[-1] if segments else ""), added, removed


def install_config(path, original, updated):
    metadata = path.stat()
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(updated)
            if hasattr(os, "fchown"):
                os.fchown(handle.fileno(), metadata.st_uid, metadata.st_gid)
            temporary.chmod(stat.S_IMODE(metadata.st_mode))
            handle.close()
            if path.read_bytes() != original:
                raise ValueError("MPD configuration changed during generation; retry")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alsa", type=Path, default=Path("/etc/asound.conf"))
    parser.add_argument("--mpd", type=Path, default=Path("/etc/mpd.conf"))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="Report the plan, exiting 1 when changes are needed")
    modes.add_argument("--apply", action="store_true", help="Replace the configuration atomically if needed")
    args = parser.parse_args()
    try:
        path = args.mpd.resolve(strict=True)
        original = path.read_bytes()
        config = original.decode("utf-8", errors="surrogateescape")
        alsa = args.alsa.read_text(encoding="utf-8", errors="surrogateescape")
        updated, added, removed = sync_outputs(config, alsa)
        if config == updated:
            print("InnoTune MPD outputs are current")
            return 0
        if args.apply:
            install_config(path, original, updated.encode("utf-8", errors="surrogateescape"))
        print("Updated" if args.apply else "Changes needed")
        print("Add outputs:", ", ".join(added) or "none")
        print("Remove obsolete outputs:", ", ".join(removed) or "none")
        return int(args.check)
    except (OSError, ValueError) as error:
        print(f"MPD output generation failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
