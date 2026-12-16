"""Author the shortened mission in the existing native resources and artwork."""
import json
import re
import textwrap
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (0, 1, 2, 4, 5, 6, 9, 10, 11, 14, 17, 18, 19, 20, 23)
OPTIONAL = (15, 24, 25, 26, 27)
SCENES = ROOT / 'project/scenes'
ART = ROOT / 'assets/backgrounds'
NORTH = (29, 2, 6, 2)
SOUTH = (4, 32, 6, 2)
EAST = (35, 27, 2, 4)
CHART = (35, 13, 2, 3)
TITLES = {
    0:'BOARDING', 1:'WINCH DECK', 2:'CONTAINERS', 4:'CREW PASSAGE',
    5:'MESS HALL', 6:'SECURITY', 9:'PUMP CONTROL', 10:'ENGINE ROOM',
    11:'GENERATOR', 14:'ARCHIVE', 15:'RADIO ROOM', 17:'BRIDGE',
    18:'CIPHER VAULT', 19:'MISSILE CARGO', 20:'LAUNCH CONTROL',
    23:'LIFEBOAT', 24:'INFIRMARY', 25:'ARMORY', 26:'CHART ROOM', 27:'VENTILATION',
}
PATROLS = {
    4: ((8,25,'right'), (23,22,'up'), (32,14,'up'), (10,13,'right')),
    5: ((6,23,'up'), (18,16,'right'), (33,9,'down'), (28,26,'left')),
    6: ((6,25,'right'), (31,22,'left'), (24,8,'right'), (14,20,'right')),
    27: ((6,27,'up'), (8,27,'up'), (6,29,'up'), (8,29,'up')),
}
TERMINALS = {4:(9,17), 5:(32,9), 6:(22,14), 27:(7,25)}
VENT_EXIT = (4, 15, 2, 4)


def load(path):
    return json.loads(path.read_text())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(data, indent=2) + '\n'
    if not path.exists() or path.read_text() != content:
        path.write_text(content)


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'dead-drop/' + key))


def room(n):
    return SCENES / f'sector_{n:02d}'


def event(key, command, args, children=None):
    data = {'id': uid('mission/' + key), 'command': command, 'args': args}
    if children is not None:
        data['children'] = children
    return data


def script_events(script):
    for entry in script:
        yield entry
        for branch in entry.get('children', {}).values():
            yield from script_events(branch)


def number(value):
    return {'type': 'number', 'value': value}


def pages(message):
    result = []
    for page in message.split('|'):
        lines = textwrap.wrap(page, 19, break_long_words=False, break_on_hyphens=False)
        result.extend('\n'.join(lines[i:i+3]) for i in range(0, len(lines), 3))
    return result


def command(key, op, value=0):
    return event(key, 'EVENT_DEAD_DROP', {'op': op, 'value': value})


def switch_args(destination, x, y, direction):
    return {'sceneId': uid(f'room/{destination}'), 'x': number(x), 'y': number(y),
            'direction': direction, 'fadeSpeed': '2'}


def retarget(n, name, destination, x, y, direction):
    path = room(n) / 'triggers' / f'{name}.gbsres'
    data = load(path)
    switches = [e for e in script_events(data['script']) if e['command']=='EVENT_SWITCH_SCENE']
    assert len(switches) == 1, path
    switches[0]['args'].update(switch_args(destination, x, y, direction))
    save(path, data)


def trigger(n, name, rect, destination, landing, label, conditions=(), blocked=None, direction='left'):
    path = room(n) / 'triggers' / f'{name}.gbsres'
    x, y, width, height = rect
    key = f'{n}/{name}'
    script = [event(key+'/switch', 'EVENT_SWITCH_SCENE', switch_args(destination, *landing, direction))]
    if blocked:
        failure = [
            command(key+'/hide', 4),
            event(key+'/message', 'EVENT_TEXT', {'text': pages(blocked)}),
            event(key+'/step-back', 'EVENT_ACTOR_SET_POSITION',
                  {'actorId': 'player', 'x': number(x-3), 'y': number(y+1)}),
        ]
        for flag in reversed(conditions):
            script = [event(f'{key}/check-{flag}', 'EVENT_IF', {'condition': {
                'type': 'eq', 'valueA': {'type': 'variable', 'value': str(flag)}, 'valueB': number(1)
            }}, {'true': script, 'false': failure if flag == conditions[0] else [
                {**item, 'id': uid(f'{key}/blocked-{flag}/{i}')} for i,item in enumerate(failure)
            ]})]
    data = load(path) if path.exists() else {
        '_resourceType': 'trigger', 'id': uid(f'trigger/{n}/{name}'),
        '_index': {'north':0,'south':1,'side':2,'west':3,'engineering':3,'return':3,'chart':4}[name],
        'name': name, 'symbol': f'trigger_s{n}_{name}', 'leaveScript': [],
    }
    # An existing grille keeps its original switch event identity.
    if name == 'north' and path.exists():
        old_switch = next(e for e in script_events(data['script']) if e['command']=='EVENT_SWITCH_SCENE')
        script[0]['id'] = old_switch['id']
    data.update(x=x, y=y, width=width, height=height, script=script)
    save(path, data)
    if label:
        SIGNS[n][name] = (rect, label)


SIGNS = {n: {} for n in (*MAIN, *OPTIONAL)}
SIGNS[0]['south'] = (SOUTH, None)
SIGNS[23]['north'] = (NORTH, None)


def update_text(path, old_prefix, message):
    data = load(path)
    new_pages = pages(message)
    for entry in script_events(data['script']):
        if entry['command'] == 'EVENT_TEXT' and (
            entry['args']['text'] == new_pages or entry['args']['text'][0].startswith(old_prefix)
        ):
            entry['args']['text'] = new_pages
            save(path, data)
            return
    raise AssertionError(f'Missing dialogue in {path}: {old_prefix}')



def require_flags(path, parent_flag, flags, key, message, reset_position=None):
    data = load(path)
    parent = next(
        entry for entry in script_events(data['script'])
        if entry['command'] == 'EVENT_IF'
        and entry['args']['condition']['valueA'].get('value') == str(parent_flag)
    )
    accepted = parent['children']['true']
    if accepted[0]['id'] == uid(f'mission/{key}/{flags[0]}'):
        return
    for flag in reversed(flags):
        branch = f'{key}/{flag}'
        failure = [command(branch+'/hide', 4),
                   event(branch+'/message', 'EVENT_TEXT', {'text': pages(message)})]
        if reset_position:
            x,y = reset_position
            failure.append(event(branch+'/step-back', 'EVENT_ACTOR_SET_POSITION',
                                 {'actorId': 'player', 'x': number(x), 'y': number(y)}))
        accepted = [event(branch, 'EVENT_IF', {'condition': {
            'type': 'eq', 'valueA': {'type': 'variable', 'value': str(flag)}, 'valueB': number(1)
        }}, {'true': accepted, 'false': failure})]
    parent['children']['true'] = accepted
    save(path, data)


def author_graph():
    for previous, following in zip(MAIN, MAIN[1:]):
        retarget(previous, 'north', following, 6, 29, 'up')
        retarget(following, 'south', previous, 31, 5, 'down')
        SIGNS[previous]['north'] = (NORTH, TITLES[following])
        SIGNS[following]['south'] = (SOUTH, TITLES[previous])

    for parent, side in ((4,27), (5,24), (6,25)):
        retarget(parent, 'side', side, 6, 29, 'up')
        retarget(side, 'south', parent, 31, 28, 'left')
        SIGNS[parent]['side'] = (EAST, TITLES[side])
        SIGNS[side].update(south=(SOUTH, TITLES[parent]), north=(NORTH, None))

    trigger(27, 'north', NORTH, 6, (7,17), 'SECURITY', direction='right')
    trigger(6, 'west', VENT_EXIT, 27, (31,7), 'VENTILATION', direction='down')
    trigger(14, 'side', EAST, 15, (6,29), 'RADIO ROOM', direction='up')
    retarget(15, 'south', 14, 31, 28, 'left')
    radio_north = room(15)/'triggers/north.gbsres'
    sealed = load(radio_north)
    sealed['script'] = []
    save(radio_north, sealed)
    SIGNS[15].update(south=(SOUTH, 'ARCHIVE'), north=(NORTH, None))
    trigger(17, 'chart', CHART, 26, (6,29), 'CHART ROOM', direction='up')
    retarget(26, 'south', 17, 31, 14, 'left')
    SIGNS[26].update(south=(SOUTH, 'BRIDGE'), north=(NORTH, None))

    trigger(17, 'engineering', EAST, 9, (28,8), 'PUMP SHORTCUT',
            (0,), 'Pump shortcut locked. Copy the bridge manifest first.', direction='up')
    trigger(10, 'return', EAST, 17, (31,28), 'BRIDGE SHORTCUT',
            (3,4), 'Bridge shortcut locked. Arm the pump and engine charges first.', direction='left')

    require_flags(room(10)/'actors/09.gbsres', 0, (3,), '10/coolant',
                  'Arm the coolant charge in Pump Control first. Take the south hatch.')
    require_flags(room(17)/'triggers/north.gbsres', 0, (3,4), '17/charges',
                  'Arm both Engineering charges first. Use the east pump shortcut.', (31,5))

    # Keep the original briefs and objective events, including their resource IDs.
    briefs = {
        6: ('SECURITY. Get the', 'SECURITY. Hold A at the mint terminal in the center booth to copy the access card.'),
        9: ('PUMP CONTROL.', 'PUMP CONTROL. Continue north to the bridge for arming codes.'),
        10: ('ENGINE ROOM.', 'ENGINE ROOM. Continue north to the generator. The east lift returns to the bridge after both charges are armed.'),
        17: ('BRIDGE. Copy the', 'BRIDGE. Copy the manifest at the mint terminal. Take the east pump shortcut when it opens.'),
    }
    for n,(prefix,message) in briefs.items():
        update_text(room(n)/'scene.gbsres', prefix, message)

    messages = [
        (4,'The dark floor','CREW PASSAGE. North goes through Mess Hall. The east vent leads to a side door into Security.'),
        (6,'ACCESS CARD COPIED.','ACCESS CARD COPIED. Take the north hatch to Pump Control.'),
        (6,'The card opens','The north hatch to Pump Control is open.'),
        (9,'CHARGE 1 / COOLANT.','COOLANT CHARGE ARMED. Go north to the Engine Room and arm the regulator.'),
        (10,'CHARGE 2 /','REGULATOR CHARGE ARMED. Take the east bridge shortcut, then go north to the Cipher Vault.'),
        (17,'MANIFEST COPIED.','MANIFEST COPIED. The east pump shortcut is open. Arm the coolant and regulator charges.|Security teams are moving into Engineering.'),
        (17,'Arm both','Use the east pump shortcut if the charges are still missing.'),
        (20,'UPLINK ERASED.','UPLINK ERASED. The charges will fire after extraction. Take the north hatch to the lifeboat.'),
        (27,'The hatch north','VENTILATION. Press SELECT to crouch through the grating. The far hatch leads into Security.'),
    ]
    # The original Ventilation console takes the first generic hint.
    for n,prefix,message in messages:
        update_text(room(n)/'actors/09.gbsres', prefix, message)

    update_text(room(6)/'triggers/north.gbsres', 'Copy the access',
                'Copy the access card at the mint terminal in the center of Security.')
    for n,flag,phase in ((9,3,6), (18,10,7)):
        path = room(n)/'actors/09.gbsres'
        actor = load(path)
        objective_branch = next(
            branch for entry in script_events(actor['script'])
            for branch in entry.get('children', {}).values()
            if any(child['command']=='EVENT_SET_VALUE' and child['args']['variable']==str(flag)
                   for child in branch)
        )
        phase_event = command(f'{n}/phase', 6, phase)
        if not any(e['id']==phase_event['id'] for e in objective_branch):
            objective_branch.insert(0, phase_event)
        save(path, actor)

    for n,positions in PATROLS.items():
        for i,(x,y,direction) in enumerate(positions, 1):
            for actor_index in (i, i+4):
                file = room(n)/'actors'/f'{actor_index:02d}.gbsres'
                actor = load(file)
                actor.update(x=x, y=y, direction=direction)
                save(file, actor)
        file = room(n)/'actors/09.gbsres'
        actor = load(file)
        x,y = TERMINALS[n]
        actor.update(x=x, y=y)
        save(file, actor)


def decode(value):
    return [int(byte,16) for byte,count in re.findall(r'([0-9a-f]{2})([0-9a-f]+)\+', value)
            for _ in range(int(count,16))]


def encode(values):
    from itertools import groupby
    return ''.join(f'{value:02x}{sum(1 for _ in run):x}+' for value,run in groupby(values))


def paint_world():
    from PIL import Image, ImageDraw

    shades = ['#e0f8cf','#86c06c','#306850','#071821']
    font = Image.open(ROOT/'assets/fonts/bench-mono.png').convert('RGB')
    tiles = {
        'floor': ('22222222',)*7 + ('22222223',),
        'shadow': ('33333333','32333333')*4,
        'wall': ('00000003','11111113','23333323','23232323','23333323','23232323','22222223','33333333'),
        'desk': ('00000003','01111113','01222213','01200213','01333313','02222223','22333323','33333333'),
        'table': ('00000003','01111113','01212213','01222113','01111113','02323223','22222223','33333333'),
        'duct': ('33333333','21212123','23232323','21212123','23232323','21212123','23232323','33333333'),
        'door': ('00111100','01222210','01211210','01200210','01200210','01211210','01222210','00111100'),
        'console': ('11111113','13000313','13222313','13003313','13333313','11222213','11111113','33333333'),
    }
    tile_images = {}
    for key,rows in tiles.items():
        tile = Image.new('RGB',(8,8))
        painter = ImageDraw.Draw(tile)
        for y,row in enumerate(rows):
            for x,shade in enumerate(row):
                painter.point((x,y),fill=shades[int(shade)])
        tile_images[key] = tile

    rooms_path = ROOT/'design/rooms.json'
    rooms = load(rooms_path)
    for n, signs in SIGNS.items():
        art = ART/f'sector_{n:02d}.png'
        background = art.with_suffix('.png.gbsres')
        asset = load(background)
        scene_path = room(n)/'scene.gbsres'
        scene = load(scene_path)
        image = Image.open(art).convert('RGB')
        attrs = decode(asset['tileColors'])
        collision = decode(scene['collisions'])

        def fill(x,y,w,h,tile,palette,flags):
            for row in range(y,y+h):
                for col in range(x,x+w):
                    image.paste(tile_images[tile],(8*col,8*row))
                    attrs[row*40+col] = palette
                    collision[row*40+col] = flags

        def label(text, x, y):
            painter = ImageDraw.Draw(image)
            painter.rectangle((x,y-1,x+6*len(text)+2,y+7),fill=shades[3])
            for i,char in enumerate(text):
                glyph = max(0,ord(char)-32)
                for dy in range(7):
                    for dx in range(6):
                        if font.getpixel(((glyph%16)*8+dx,(glyph//16)*8+dy))[1] < 180:
                            painter.point((x+2+i*6+dx,y+dy),fill=shades[0])
            for row in range((y-1)//8,(y+7)//8+1):
                for col in range(x//8,(x+6*len(text)+2)//8+1):
                    attrs[row*40+col] = 4

        if n in TERMINALS:
            fill(0,0,40,36,'wall',6,15)
            if n == 27:
                fill(4,24,9,10,'shadow',3,16)
                fill(12,26,19,4,'duct',4,32)
                fill(29,2,6,28,'shadow',3,16)
                label('SELECT: CROUCH',33,24*8+1)
            else:
                fill(3,2,34,32,'floor',1,0)
                if n == 4:
                    fill(4,22,12,9,'shadow',3,16)
                    fill(16,4,3,9,'wall',6,15)
                    fill(16,17,3,7,'wall',6,15)
                    fill(5,6,7,5,'desk',5,15)
                    fill(22,11,6,7,'table',5,15)
                    fill(23,27,6,5,'desk',5,15)
                if n == 5:
                    fill(4,24,8,8,'shadow',3,16)
                    fill(11,10,7,4,'table',5,15)
                    fill(23,10,7,4,'table',5,15)
                    fill(11,19,7,4,'table',5,15)
                    fill(23,19,7,4,'table',5,15)
                if n == 6:
                    fill(4,13,24,4,'shadow',3,16)
                    fill(4,17,7,4,'shadow',3,16)
                    fill(10,17,6,2,'desk',5,15)
                    fill(18,11,10,2,'wall',6,15)
                    fill(18,16,10,2,'wall',6,15)
                    fill(13,23,8,4,'desk',5,15)
                    fill(24,26,6,5,'desk',5,15)
                    label('ACCESS CARD',19*8,10*8+1)
            tx,ty = TERMINALS[n]
            fill(tx,ty,2,1,'console',4,16)
            if n != 27:
                label(TITLES[n],4*8,3*8+1)

        for name,(rect,title) in signs.items():
            x,y,w,h = rect
            if title is None:
                fill(x,y,w,h,'wall',6,15)
                # Cover the original arrow when the stock layout has no hatch here.
                fill(x+2,y+(2 if name=='north' else -1),1,1,'floor',1,0)
                continue
            fill(x,y,w,h,'door',4,0)
            if name == 'north':
                label('^ '+title, max(8,(x+w)*8-6*(len(title)+2)-4), (y+h)*8+1)
            elif name == 'south':
                label('V '+title, x*8, (y-2)*8+1)
            elif name == 'west':
                label('< '+title, x*8, (y-1)*8+1)
            else:
                label(title+' >', x*8-6*(len(title)+2)-4, (y-2)*8+1)

        image.save(art)
        asset['tileColors'] = encode(attrs)
        scene['collisions'] = encode(collision)
        rooms[n]['tileColors'] = asset['tileColors']
        rooms[n]['collisions'] = scene['collisions']
        save(background, asset)
        save(scene_path, scene)
    save(rooms_path, rooms)


def author_mission():
    author_graph()
    paint_world()


if __name__ == '__main__':
    author_mission()
