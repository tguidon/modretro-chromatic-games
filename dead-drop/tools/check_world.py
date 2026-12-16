"""Check native routes and gates. Runtime verification uses the built ROM."""
import collections
import json

from author_mission import MAIN, OPTIONAL, ROOT, VENT_EXIT, decode, room, script_events, uid

CORNERS = ((3, 1), (12, 1), (3, 7), (12, 7))


def load(path):
    return json.loads(path.read_text())


def free(cols, x, y, crawl=False):
    mask = 15 if crawl else 47
    for dx, dy in CORNERS:
        xx, yy = x + dx, y + dy
        if not (0 <= xx < 320 and 0 <= yy < 288):
            return False
        if cols[(yy // 8) * 40 + xx // 8] & mask:
            return False
    return True


def touches(x, y, trigger):
    # The native 16×8 player bounds are wider than the movement probes.
    return (
        x < (trigger['x'] + trigger['width']) * 8
        and x + 15 >= trigger['x'] * 8
        and y < (trigger['y'] + trigger['height']) * 8
        and y + 7 >= trigger['y'] * 8
    )


def reachable(cols, start, crawl=False, barriers=()):
    todo = collections.deque([start])
    previous = {start: None}
    while todo:
        x, y = todo.popleft()
        for dx, dy in ((0, -4), (4, 0), (0, 4), (-4, 0)):
            q = x + dx, y + dy
            if q not in previous and free(cols, *q, crawl=crawl) and not any(
                touches(*q, barrier) for barrier in barriers
            ):
                previous[q] = x, y
                todo.append(q)
    return previous


def switches(trigger):
    return [event['args'] for event in script_events(trigger['script'])
            if event['command'] == 'EVENT_SWITCH_SCENE']


def available(script, flags):
    for entry in script:
        if entry['command'] == 'EVENT_SWITCH_SCENE':
            return entry['args']['sceneId']
        if entry['command'] == 'EVENT_IF':
            flag = int(entry['args']['condition']['valueA']['value'])
            result = available(entry['children']['true' if flag in flags else 'false'], flags)
            if result is not None:
                return result
    return None


def route_points(previous, end):
    positions = []
    p = end
    while previous[p] is not None:
        positions.append(p)
        p = previous[p]
    positions.reverse()
    waypoints = []
    direction = None
    for q in positions:
        next_direction = q[0] - p[0], q[1] - p[1]
        if direction is not None and next_direction != direction:
            waypoints.append(p)
        p, direction = q, next_direction
    if positions:
        waypoints.append(end)
    return waypoints, 4 * len(positions)


def main():
    active = (*MAIN, *OPTIONAL)
    scenes = {}
    for n in range(28):
        folder = room(n)
        scene = load(folder / 'scene.gbsres')
        cols = decode(scene['collisions'])
        assert len(cols) == 1440, scene['name']
        actors = list((folder / 'actors').glob('*.gbsres'))
        assert len(actors) == 10, scene['name']
        for i in range(1, 5):
            guard = load(folder / 'actors' / f'{i:02d}.gbsres')
            assert free(cols, guard['x'] * 8, guard['y'] * 8), f'{scene["name"]} guard {i}'
        triggers = {}
        for file in (folder / 'triggers').glob('*.gbsres'):
            trigger = load(file)
            if switches(trigger):
                triggers[file.stem] = trigger
        console = load(folder / 'actors/09.gbsres')
        scenes[n] = cols, triggers, (console['x'] * 8, console['y'] * 8)

    by_id = {uid(f'room/{n}'): n for n in active}
    entries = collections.defaultdict(set, {0: {(48, 232)}})
    for n in active:
        for name, trigger in scenes[n][1].items():
            for landing in switches(trigger):
                assert landing['sceneId'] in by_id, f'Inactive destination from {n}/{name}'
                target = by_id[landing['sceneId']]
                x, y = (landing[key]['value'] * 8 for key in ('x', 'y'))
                cols, destination_triggers, _ = scenes[target]
                assert free(cols, x, y), f'Blocked landing from {n}/{name} to {target}'
                assert not any(touches(x, y, t) for t in destination_triggers.values()), (
                    f'Landing from {n}/{name} overlaps a trigger in {target}'
                )
                entries[target].add((x, y))

    required = {6: {1}, 11: {2}, 17: {0, 3, 4}, 18: {3, 4, 10}, 19: {5}, 20: {6}}
    for n, target in zip(MAIN, MAIN[1:]):
        north = scenes[n][1]['north']['script']
        flags = required.get(n, set())
        assert available(north, flags) == uid(f'room/{target}')
        for missing in flags:
            assert available(north, flags - {missing}) is None

    for n, name, target, flags in (
        (4, 'side', 27, set()), (27, 'north', 6, set()), (6, 'west', 27, set()),
        (17, 'engineering', 9, {0}), (10, 'return', 17, {3, 4}),
    ):
        script = scenes[n][1][name]['script']
        assert available(script, flags) == uid(f'room/{target}')
        for missing in flags:
            assert available(script, flags - {missing}) is None

    plans = []
    for n in active:
        cols, triggers, terminal = scenes[n]
        assert entries[n], n
        assert free(cols, *terminal), f'Blocked terminal in {n}'
        for start in sorted(entries[n]):
            movement = reachable(cols, start, crawl=n == 27, barriers=tuple(triggers.values()))
            assert terminal in movement, f'Terminal unreachable from {start} in room {n}'
            destinations = {}
            for name, trigger in triggers.items():
                barriers = tuple(t for key,t in triggers.items() if key != name)
                approach = reachable(cols, start, crawl=n == 27, barriers=barriers)
                end = next((p for p in approach if touches(*p, trigger)), None)
                assert end is not None, f'{n}/{name} unreachable from {start}'
                destinations[name] = route_points(approach, end)[0]
            plans.append({'sector': n, 'start': start,
                          'terminal': route_points(movement, terminal)[0], 'exits': destinations})

    vent, triggers, _ = scenes[27]
    assert not any(touches(*p, triggers['north']) for p in reachable(vent, (48, 232)))
    assert any(touches(*p, triggers['north']) for p in reachable(vent, (48, 232), crawl=True))
    assert (scenes[6][1]['west']['x'], scenes[6][1]['west']['y']) == VENT_EXIT[:2]
    for n in (9, 10):
        assert all(free(scenes[n][0], x * 8, y * 8) for x,y in ((6, 23), (31, 25)))

    (ROOT/'design/navigation.json').write_text(json.dumps(plans, indent=2) + '\n')
    print('PASS: 15 main rooms, 5 optional rooms, both Security routes, and both shortcut gates.')
    print('PASS: active landings avoid triggers. Standing players cannot cross Ventilation.')
    print('PASS: every active entry can reach its terminal and each exit; patrol spawns are clear.')


if __name__ == '__main__':
    main()
