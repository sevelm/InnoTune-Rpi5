"""Reconcile USB hub port assignments without using the target's ALSA aliases as identities."""

import re
from typing import NamedTuple


ZONE = re.compile(r'(?:0[1-9]|10)')
ROOT = re.compile(r'/devices/(?:[A-Za-z0-9._:-]+/)+usb([1-9][0-9]*)')
NODE = re.compile(r'([1-9][0-9]*)-([1-9][0-9]*(?:\.[1-9][0-9]*){0,6})')
INTERFACE = re.compile(r'[1-9][0-9]*\.[0-9]+')


class Port(NamedTuple):
    root: str
    bus: str
    chain: tuple
    interface: str

    def path(self, chain):
        branches = [self.bus + '-' + '.'.join(map(str, chain[:i])) for i in range(1, len(chain) + 1)]
        return '/'.join([self.root, *branches, branches[-1] + ':' + self.interface, 'sound', 'card'])


def parse_path(path):
    if not isinstance(path, str) or len(path) > 1024 or '..' in path.split('/') or '.' in path.split('/'):
        raise ValueError('Ungültiger USB-Portpfad.')
    parts = path.split('/')
    if parts[-2:] != ['sound', 'card'] or len(parts) < 7:
        raise ValueError('Ungültiger USB-Portpfad.')
    node, separator, interface = parts[-3].partition(':')
    match = NODE.fullmatch(node)
    if not match or not separator or not INTERFACE.fullmatch(interface):
        raise ValueError('Ungültige USB-Schnittstelle.')
    bus, branches = match.groups()
    chain = tuple(map(int, branches.split('.')))
    root = '/'.join(parts[:-3-len(chain)])
    base = ROOT.fullmatch(root)
    if not base or base[1] != bus or max(chain) > 255:
        raise ValueError('Ungültiger USB-Portpfad.')
    port = Port(root, bus, chain, interface)
    if port.path(chain) != path:
        raise ValueError('Unvollständiger USB-Portpfad.')
    return port


def read_map(data):
    result = {}
    seen = set()
    for line in data.decode('ascii').splitlines():
        if not line:
            continue
        name, _, path = line.partition(';')
        zone = name[4:]
        if not name.startswith('sndc') or not ZONE.fullmatch(zone) or zone in seen or path in result:
            raise ValueError('Die gesicherten USB-Zuordnungen sind ungültig oder doppelt.')
        parse_path(path)
        seen.add(zone)
        result[path] = zone
    return result


def render(mapping):
    return ''.join(f'sndc{zone};{path}\n' for path, zone in sorted(mapping.items(), key=lambda p: p[1])).encode('ascii')


def groups(ports):
    result = {}
    for path, port in ports.items():
        result.setdefault(port.root, {})[path] = port
    return result


def shape(ports):
    # Strip only hub ports common to all Amps on this root. Keep the final
    # socket number even on a single branch: an endpoint is not a hub.
    chains = [p.chain for p in ports.values()]
    common = 0
    for indexes in zip(*[c[:-1] for c in chains]):
        if len(set(indexes)) != 1:
            break
        common += 1
    prefix = chains[0][:common]
    return prefix, {(p.chain[common:], p.interface): path for path, p in ports.items()}


def other_branch(paths, prefix, required):
    # A previously empty but identically wired hub branch could produce the
    # same handful of endpoints. Do not treat it as an identifiable amplifier.
    sample, interface = next(iter(required))
    for chain, kind in paths:
        if kind != interface or chain[-len(sample):] != sample:
            continue
        alternative = chain[:-len(sample)]
        if alternative != prefix and all((alternative + tail, k) in paths for tail, k in required):
            return True
    return False


def inferred_ports(saved, online, live, exact):
    if not online or len(online) != len(live):
        return {}
    old_ports = {p: parse_path(p) for p in saved}
    old_groups = groups({p: old_ports[p] for p in online})
    new_groups = groups(live)
    if len(old_groups) != len(new_groups):
        return {}
    # Match the complete shape for each controller, retaining ALL solutions.
    # Identical trees on two different controllers cannot identify a socket.
    old_roots = sorted(old_groups)
    candidates = {}
    for old in old_roots:
        old_prefix, old_shape = shape(old_groups[old])
        known = {(p.chain, p.interface) for p in old_ports.values() if p.root == old}
        ambiguous_branch = other_branch(known, old_prefix, old_shape)
        options = {}
        for new, new_ports in new_groups.items():
            if old != new and (old in new_groups or new in old_groups):
                continue
            new_prefix, new_shape = shape(new_ports)
            if old_shape.keys() != new_shape.keys():
                continue
            if old == new and old_prefix != new_prefix:
                continue
            if old != new and ambiguous_branch:
                continue
            ref = next(iter(new_ports.values()))
            proposal = {}
            for path, port in old_ports.items():
                if port.root != old:
                    continue
                # Offline ports on a different physical root can only be
                # reserved below the verified common external hub.
                if old == new:
                    target = path
                elif port.chain[:len(old_prefix)] == old_prefix and len(port.chain) > len(old_prefix):
                    chain = new_prefix + port.chain[len(old_prefix):]
                    if len(chain) > 7:
                        continue
                    target = ref._replace(interface=port.interface).path(chain)
                else:
                    continue
                proposal[target] = saved[path]
            if any(proposal.get(new_shape[k]) != online[p] for k, p in old_shape.items()):
                continue
            options[new] = proposal
        candidates[old] = options
        if not options:
            return {}

    # At most ten zones. Check perfect matchings using a bounded DP over the
    # controller subsets, then keep only controller pairs shared by all cases.
    new_roots = sorted(new_groups)
    options = [[(i, candidates[old][new]) for i, new in enumerate(new_roots) if new in candidates[old]]
               for old in old_roots]
    viable = {0: {}}
    for choices in options:
        after = {}
        for used, definite in viable.items():
            for i, proposal in choices:
                if used & (1 << i):
                    continue
                merged = {**definite, **proposal}
                state = used | (1 << i)
                if state in after:
                    merged = {p: z for p, z in after[state].items() if merged.get(p) == z}
                after[state] = merged
        viable = after
    result = next(iter(viable.values()), {})
    if any(result.get(p, z) != z for p, z in exact.items()):
        return {}
    return result


def match_usb(saved, previous, current, choices=None, extra_zones=()):
    """Return UI state and the persistent/current map bytes (or None if pending)."""
    stored = read_map(saved)
    old_live = read_map(previous) if previous is not None else stored
    if any(stored.get(path) != zone for path, zone in old_live.items()):
        raise ValueError('Alte USB-Portliste und Belegung widersprechen sich.')
    if len(current) > 10:
        raise ValueError('Mehr als zehn InnoAmps angeschlossen.')
    live = {p: parse_path(p) for p in sorted(current)}
    roots = {port.root for port in live.values()}
    # Same controller and kernel port paths imply stable physical sockets,
    # including empty sockets on any controller still observed on this board.
    stable = {p: z for p, z in stored.items() if parse_path(p).root in roots}
    exact = {p: z for p, z in stable.items() if p in live}
    mapped = inferred_ports(stored, old_live, live, exact)
    mapped.update(stable)
    assigned = {p: mapped[p] for p in live if p in mapped}
    pending = [p for p in live if p not in assigned]
    free = sorted(set(stored.values()) - set(assigned.values()))
    extra = set()
    if len(pending) > len(free):
        extra = set(extra_zones) - set(stored.values())
        if any(not isinstance(z, str) or not ZONE.fullmatch(z) for z in extra):
            raise ValueError('Ungültige zusätzliche Zonennummer.')
        free = sorted(set(free) | extra)
    proposals = [{'port': p, 'label': 'USB ' + live[p].bus + ' / Port ' + '.'.join(map(str, live[p].chain))}
                 for p in pending]
    summary = {'status': 'choice', 'assigned': assigned, 'pending': proposals, 'zones': free,
               'extra': sorted(extra), 'reserved': [], 'unplaced': []}
    if choices == {'action': 'later'}:
        summary['status'] = 'deferred'
        return summary, None, None
    if choices is not None:
        if (not isinstance(choices, dict) or set(choices) != set(pending)
                or any(not isinstance(z, str) or z not in free for z in choices.values())
                or len(set(choices.values())) != len(choices)):
            raise ValueError('USB-Zuordnung ist unvollständig, doppelt oder nicht mehr gültig.')
        # A manual decision may move an old offline slot to a different port.
        mapped = {p: z for p, z in mapped.items() if z not in choices.values()}
        assigned.update(choices)
        mapped.update(choices)
    if (pending and choices is None) or not live:
        return summary, None, None
    if len(set(mapped.values())) != len(mapped):
        raise ValueError('Mehrdeutige Zuordnung für reservierte USB-Anschlüsse.')
    summary.update(status='matched', pending=[], zones=[], extra=[],
                   reserved=sorted(set(mapped.values()) - set(assigned.values())),
                   unplaced=sorted(set(stored.values()) - set(mapped.values())))
    return summary, render(mapped), render(assigned)
