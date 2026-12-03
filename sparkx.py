#!/usr/bin/env python3
"""Local SPARKX i7 scheduler. Dry-run unless --start is specified."""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import time
import urllib.request
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

import websocket


def log(msg):
    print(f'[{dt.datetime.now().astimezone():%Y-%m-%d %H:%M:%S}] {msg}', flush=True)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Printer:
    def __init__(self, args):
        self.args = args
        self.ws = None

    def __enter__(self):
        self.ws = websocket.create_connection(
            f'ws://{self.args.ip}:{self.args.ws_port}', timeout=10,
            suppress_origin=True)
        return self

    def __exit__(self, *exc):
        try:
            self.ws.close(timeout=1)
        except Exception:
            pass

    def send(self, method, **params):
        self.ws.send(json.dumps({'method': method, 'params': params}, ensure_ascii=False))

    def receive(self, deadline):
        while time.monotonic() < deadline:
            self.ws.settimeout(max(0.1, deadline - time.monotonic()))
            try:
                raw = self.ws.recv()
            except websocket.WebSocketTimeoutException:
                return None
            require(raw != '', 'A WebSocket kapcsolat megszakadt.')
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8')
            if 'heart_beat' in raw:
                self.ws.send('ok')
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue
            err = data.get('err')
            if isinstance(err, dict) and err.get('errcode') not in (None, 0, '0'):
                raise RuntimeError(f'Creality hiba: {err}')
            return data
        return None

    def query(self, request, key, predicate=lambda x: True, timeout=20):
        self.send('get', **{request: 1})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            data = self.receive(deadline)
            if data is None:
                break
            if key in data and predicate(data[key]):
                return data[key]
        raise RuntimeError(f'Nincs megfelelő válasz: {key}')

    def files(self):
        return self.query('reqGcodeFile', 'retGcodeFileInfo2', lambda x: isinstance(x, list))

    def boxes(self):
        return self.query('boxsInfo', 'boxsInfo', lambda x: isinstance(x, dict) and 'materialBoxs' in x)

    def status(self):
        url = f'http://{self.args.ip}:{self.args.moon_port}/printer/objects/query?print_stats&webhooks&idle_timeout&heater_bed&extruder'
        headers = {}
        if os.getenv('MOONRAKER_API_KEY'):
            headers['X-Api-Key'] = os.environ['MOONRAKER_API_KEY']
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as response:
            return json.load(response)['result']['status']

    def check_idle(self):
        s = self.status()
        state = s['print_stats']['state']
        require(s['webhooks']['state'] == 'ready', 'Klipper nem üzemkész.')
        require(state in ('standby', 'complete', 'cancelled'), f'Nyomtató foglalt vagy hibás: {state}')
        require(s['idle_timeout']['state'] in ('Idle', 'Ready'), 'A nyomtató más műveletet végez.')
        require(float(s['heater_bed']['target']) == 0 and float(s['extruder']['target']) == 0,
                'A fűtés már aktív. Előbb ellenőrizd a nyomtatót.')
        log(f'Nyomtató szabad: {state}; fűtési célértékek: 0 °C.')


def color(value):
    s = str(value).strip().lstrip('#').lower()
    if len(s) == 7 and s[0] == '0':
        s = s[1:]
    require(bool(re.fullmatch(r'[0-9a-f]{6}', s)), f'Ismeretlen színformátum: {value}')
    return '#' + s


def available_slots(boxes):
    require(int(boxes.get('enable', 0)) == 1, 'A CFS nincs engedélyezve.')
    return {(int(b['id']), int(m['id'])): m
            for b in boxes['materialBoxs'] if int(b['id']) > 0 and int(b.get('state', 0)) == 1
            for m in b['materials'] if m.get('type') and m.get('color') and int(m.get('state', 0)) == 1}


def parse_mapping(text):
    pairs = re.findall(r'(T\d+[A-D])\s*=\s*T(\d+)([A-D])', text or '')
    require(pairs, 'Nincs értelmezhető CFS-hozzárendelés (match mező).')
    require(not re.sub(r'T\d+[A-D]\s*=\s*T\d+[A-D]', '', text).strip(' ,;\t\n'), 'Ismeretlen match formátum.')
    result = {tool: (int(box), ord(slot)-65) for tool, box, slot in pairs}
    require(len(result) == len(pairs), 'Ismétlődő filamentazonosító.')
    return result


def plan(file, boxes, slot_override, map_overrides, ignore_color=False):
    mapping = parse_mapping(file.get('match', ''))
    types = file.get('material', '').split(';')
    colors = file.get('materialColors', '').split(';')
    # SPARKX metadata indexes each of the four tool letters within CFS unit 1.
    require(all(re.fullmatch(r'T1[A-D]', t) for t in mapping), 'Csak az egy CFS egységgel szeletelt T1A–T1D fájlok támogatottak.')
    used = {f'T1{chr(65+i)}' for i, t in enumerate(types[:4]) if t.strip()}
    require(used == set(mapping), 'A fájl anyaglistája és a match mező eltér.')
    explicit = set()
    if slot_override:
        require(len(mapping) == 1, '--slot csak egyszínű fájlhoz használható; több színhez --map kell.')
        tool = next(iter(mapping))
        mapping[tool] = (1, ord(slot_override)-65)
        explicit.add(tool)
    for item in map_overrides:
        match = re.fullmatch(r'(T1[A-D])=([A-D])', item.upper())
        require(match, f'Hibás --map: {item}; példa: T1D=A')
        tool, slot = match.groups()
        require(tool in mapping and tool not in explicit, f'Ismeretlen vagy ismételt eszköz: {tool}')
        mapping[tool] = (1, ord(slot)-65)
        explicit.add(tool)
    slots = available_slots(boxes)
    output = []
    for tool, (box, slot) in mapping.items():
        i = ord(tool[-1])-65
        require(box == 1 and 0 <= slot < 4, 'Csak az 1. CFS A–D rekeszei támogatottak.')
        require((box, slot) in slots, f'CFS {chr(slot+65)} nem elérhető vagy nincs beállítva.')
        m = slots[(box, slot)]
        require(i < len(colors) and i < len(types) and types[i].strip(), f'Hiányos fájlmetaadat: {tool}')
        typ, col = types[i].strip(), color(colors[i])
        require(typ.casefold() == m['type'].casefold(), f'Anyagtípus eltér: {tool} {typ} / CFS {m["type"]}')
        actual = color(m['color'])
        require(actual == col or tool in explicit or ignore_color, f'Színeltérés {tool}: {col} / {actual}. Tudatos felülbírálás: --map {tool}={chr(slot+65)} vagy --ignore-color')
        if actual != col:
            log(f'FIGYELEM: szín felülbírálva: {tool} {col} -> CFS {chr(slot+65)} {actual}')
        output.append({'id': tool, 'type': typ, 'color': col, 'boxId': box, 'materialId': slot})
    require(len({(x['boxId'], x['materialId']) for x in output}) == len(output), 'Több különböző filament ugyanarra a rekeszre mutat.')
    return output


def selected_slot_fingerprint(boxes, mapping):
    """Record the selected slots' reported material and color, even when ignored."""
    slots = available_slots(boxes)
    return tuple(sorted((m['id'], m['boxId'], m['materialId'],
                         slots[(m['boxId'], m['materialId'])]['type'].casefold(),
                         color(slots[(m['boxId'], m['materialId'])]['color']))
                        for m in mapping))


def get_file(printer, filename):
    found = [f for f in printer.files() if f.get('name') == filename or f.get('path') == filename]
    require(len(found) == 1, 'A fájl nem található vagy a név nem egyedi. Használd a --list opciót.')
    f = found[0]
    p = PurePosixPath(f['path'])
    require(p.is_absolute() and 'gcodes' in p.parts and '..' not in p.parts and p.suffix.lower() == '.gcode', 'Érvénytelen G-code útvonal.')
    return f


def fingerprint(f):
    return tuple(f.get(k) for k in ('path', 'file_size', 'create_time', 'crealityUUID', 'crealityTaskId', 'material', 'materialColors', 'match'))


def wait_until(args):
    if args.at:
        try:
            naive = dt.datetime.strptime(args.at, '%Y-%m-%d %H:%M')
        except ValueError:
            raise RuntimeError('--at formátuma: YYYY-MM-DD HH:MM')
        zone = ZoneInfo(args.tz)
        target = naive.replace(tzinfo=zone)
        require(target.utcoffset() == target.replace(fold=1).utcoffset(), 'Kétértelmű vagy nem létező helyi idő (óraátállítás).')
        seconds = target.timestamp() - time.time()
        require(seconds > 0, 'A megadott időpont már elmúlt.')
    else:
        seconds = args.delay * 60
    require(math.isfinite(seconds) and seconds >= 0, 'Érvénytelen késleltetés.')
    if seconds:
        log(f'Várakozás {seconds/60:.1f} percig; semmilyen fűtési parancsot nem küldünk.')
        if args.at:
            while (remaining := target.timestamp() - time.time()) > 0:
                time.sleep(min(remaining, 30))
        else:
            time.sleep(seconds)


def configure_timelapse(p, a):
    if a.timelapse_manual:
        log('Timelapse: kézi beállítás; nem módosítjuk, API-visszaigazolás nincs. Ellenőrizd a gyári felületen.')
        return
    timelapse = int(not a.no_timelapse)
    p.send('set', videoElapse=timelapse)
    p.query('ReqPrinterPara', 'videoElapse', lambda x: str(x) == str(timelapse))
    log('Timelapse kapcsoló visszaigazolva.')


def run(a):
    require(math.isfinite(a.delay) and a.delay >= 0, 'Érvénytelen --delay.')
    with Printer(a) as p:
        if a.list:
            for f in p.files():
                print(f'{f.get("name")} | {f.get("material")} | {f.get("match")}')
            return
        if a.slots:
            for (b, i), m in available_slots(p.boxes()).items():
                print(f'CFS {b}{chr(65+i)}: {m["type"]} {color(m["color"])}')
            return
        f = get_file(p, a.file)
        boxes = p.boxes()
        mapping = plan(f, boxes, a.slot, a.map, a.ignore_color)
        if a.cfs_no_ack:
            require(parse_mapping(f['match']) == {m['id']: (m['boxId'], m['materialId']) for m in mapping},
                    '--cfs-no-ack csak a fájl eredeti CFS-hozzárendelésével használható. Eltérő --map esetén visszaigazolás szükséges.')
        original_slots = selected_slot_fingerprint(boxes, mapping)
        original = fingerprint(f)
        p.check_idle()
    log(f'Fájl: {f["path"]}')
    for m in mapping:
        log(f'{m["id"]} -> CFS {chr(65+m["materialId"])} ({m["type"]} {m["color"]})')
    tl_mode = 'kézi (nem ellenőrzött)' if a.timelapse_manual else str(not a.no_timelapse)
    log(f'Kalibráció: {not a.no_calibration}; timelapse: {tl_mode}; világítás bekapcsolása: {not a.no_light}')
    if a.cfs_no_ack:
        log('CFS mód: eredeti fájlmapping; külön indítási visszaigazolás nélkül.')
    if not a.start:
        log('TESZT: nem módosítottunk beállítást és nem indítunk nyomtatást. Éles indításhoz: --start.')
        return
    wait_until(a)
    with Printer(a) as p:
        p.check_idle()
        f = get_file(p, a.file)
        require(fingerprint(f) == original, 'A fájl megváltozott a várakozás alatt.')
        boxes = p.boxes()
        require(plan(f, boxes, a.slot, a.map, a.ignore_color) == mapping, 'A filament-hozzárendelés megváltozott.')
        require(selected_slot_fingerprint(boxes, mapping) == original_slots, 'A kiválasztott CFS rekeszek jelentett anyaga vagy színe megváltozott a várakozás alatt.')
        configure_timelapse(p, a)
        if not a.no_light:
            p.send('set', lightSw=1)
        if not a.cfs_no_ack:
            send_mapping_and_verify(p, f, mapping)
            p.check_idle()
            send_start(p, f, a)
    if a.cfs_no_ack:
        # OrcaSlicer sends both messages on a fresh connection, without an intermediate read.
        with Printer(a) as p:
            p.check_idle()
            log('FIGYELEM: CFS-hozzárendelés visszaigazolása kihagyva (OrcaSlicer protokoll). A tényleges rekeszeket ellenőrizd a gyári felületen.')
            p.send('set', colorMatch={'path': f['path'], 'list': mapping})
            send_start(p, f, a)
    monitor_start(Printer(a), f)


def send_mapping_and_verify(p, f, mapping):
    p.send('set', colorMatch={'path': f['path'], 'list': mapping})
    expected = {(m['id'], m['boxId'], m['materialId']) for m in mapping}
    def correct_match(b):
        return isinstance(b, dict) and {(m['id'], int(m['boxId']), int(m['materialId'])) for m in b.get('colorMatch', [])} == expected
    p.query('boxsInfo', 'boxsInfo', correct_match)
    log('CFS hozzárendelés visszaigazolva.')


def send_start(p, f, a):
    log('Indítási parancs küldése (egyszer, automatikus újrapróbálkozás nélkül).')
    try:
        p.send('set', multiColorPrint={'gcode': f['path'], 'enableSelfTest': int(not a.no_calibration)})
    except Exception as e:
        raise RuntimeError('Az indítás kimenetele ismeretlen. Ellenőrizd a gépet; ne küldd újra automatikusan.') from e


def monitor_start(p, f):
    deadline = time.monotonic() + 90
    expected_name = PurePosixPath(f['path']).name
    while time.monotonic() < deadline:
        try:
            s = p.status()['print_stats']
            if s['state'] == 'printing' and PurePosixPath(s.get('filename','')).name == expected_name:
                log('Moonraker: a kiválasztott fájl nyomtatása elindult. A kalibráció és videó elkészülte külön ellenőrizendő.')
                return
            if s['state'] in ('error', 'paused'):
                raise RuntimeError(f'Nyomtató állapota: {s["state"]}. Ellenőrizd a gépet.')
        except (OSError, KeyError, ValueError) as e:
            log(f'Állapotlekérdezési hiba: {e}')
        # The printer may close the command socket after accepting the job.
        # Poll only Moonraker; never resend an uncertain start.
        time.sleep(2)
    raise RuntimeError('Az indítás még nem igazolható (lehet, hogy gyári előkészítés fut). Ellenőrizd a gépet; ne indítsd újra automatikusan.')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ip', default=os.getenv('PRINTER_IP', '').strip())
    ap.add_argument('--ws-port', type=int, default=9999)
    ap.add_argument('--moon-port', type=int, default=7125)
    ap.add_argument('--tz', default=os.getenv('TZ', 'Europe/Budapest'))
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--list', action='store_true', help='G-code fájlok listája')
    mode.add_argument('--slots', action='store_true', help='CFS rekeszek listája')
    mode.add_argument('--file', help='Pontos G-code fájlnév vagy útvonal')
    ap.add_argument('--slot', type=str.upper, choices=list('ABCD'), help='Egyszínű nyomtatás rekesze')
    ap.add_argument('--map', action='append', default=[], help='Többszínű felülbírálás, pl. T1D=A; ismételhető')
    ap.add_argument('--ignore-color', action='store_true', help='Eltérő színkód csak figyelmeztetés; a fájl CFS-hozzárendelése megmarad')
    schedule = ap.add_mutually_exclusive_group()
    schedule.add_argument('--delay', type=float, default=0, help='Késleltetés percben')
    schedule.add_argument('--at', help='Helyi idő: YYYY-MM-DD HH:MM')
    ap.add_argument('--start', action='store_true', help='Éles indítás; nélküle csak teszt')
    ap.add_argument('--no-calibration', action='store_true')
    ap.add_argument('--cfs-no-ack', action='store_true', help='OrcaSlicer mód: a fájl eredeti CFS mappingjét és az indítást egymás után küldi; nincs külön CFS-visszaigazolás')
    tl = ap.add_mutually_exclusive_group()
    tl.add_argument('--no-timelapse', action='store_true', help='Timelapse kikapcsolása API-n, visszaigazolással')
    tl.add_argument('--timelapse-manual', action='store_true', help='A gyári felületen kézzel beállított Timelapse érintetlenül hagyása; nem igazolja vissza')
    ap.add_argument('--no-light', action='store_true', help='Ne változtassa a világítást')
    a = ap.parse_args()
    if not a.ip:
        ap.error('Add meg a nyomtató IP-címét a --ip kapcsolóval vagy a PRINTER_IP környezeti változóban.')
    if not a.file and (a.start or a.slot or a.map or a.delay or a.at or a.ignore_color or a.timelapse_manual or a.no_timelapse or a.cfs_no_ack):
        ap.error('Az indítási opciókhoz --file szükséges.')
    try:
        run(a)
    except KeyboardInterrupt:
        log('Szkript megszakítva. Már elküldött indítást nem von vissza.')
        return 130
    except Exception as e:
        log(f'HIBA: {e}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
