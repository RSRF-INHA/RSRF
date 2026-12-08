from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile

MODEL_VERSION = 'rsrf-b3-30t-20261204-v1'
STATIONS = {'823611': '신흥', '823613': '영종', '823631': '구월동', '823652': '검단', '823705': '청라', '823706': '송도', '823802': '길상', '831493': '영흥'}
LIMIT = 3_000_000


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Timestamp must include timezone')
    return result


def vector(value, size):
    if not isinstance(value, list) or len(value) != size or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0 for x in value):
        raise ValueError('Invalid distribution vector')
    return value


def validate_snapshot(data, now=None):
    now = now or datetime.now(timezone.utc)
    if data.get('schema_version') != 1 or data.get('mode') != 'observational_nowcast' or data.get('model_version') != MODEL_VERSION or data.get('horizon_hours') != 6 or data.get('surge_threshold') != 9:
        raise ValueError('Unexpected snapshot schema/model')
    origin, generated = timestamp(data['as_of']), timestamp(data['generated_at'])
    if origin.minute or origin.second or origin.microsecond or not origin <= generated <= now:
        raise ValueError('Invalid snapshot time')
    rows = data['forecasts']
    if not isinstance(rows, list) or not 1 <= len(rows) <= 8:
        raise ValueError('Invalid station count')
    seen = set()
    for row in rows:
        sid = row['station_id']
        if sid in seen or sid not in STATIONS or row['station_name'] != STATIONS[sid] or timestamp(row['as_of']) != origin or not isinstance(row.get('id'), str):
            raise ValueError('Invalid station/origin')
        seen.add(sid)
        for key in ('surge_probability', 'regression_surge_probability'):
            vector([row[key]], 1)
            if row[key] > 1:
                raise ValueError('Invalid probability')
        if not isinstance(row.get('reweight_supported'), bool):
            raise ValueError('Invalid support flag')
        mean, lower, upper = [vector(row[key], 6) for key in ('mean', 'lower90', 'upper90')]
        weights = vector(row['weights'], 256)
        scenarios = row['scenarios']
        if not isinstance(scenarios, list) or len(scenarios) != 256:
            raise ValueError('Invalid scenario count')
        for scenario in scenarios:
            vector(scenario, 6)
        if abs(sum(weights) - 1) > 1e-9 or any(lo > hi for lo, hi in zip(lower, upper)):
            raise ValueError('Invalid weights or intervals')
        for h in range(6):
            if abs(sum(w * s[h] for w, s in zip(weights, scenarios)) - mean[h]) > 1e-7:
                raise ValueError('Inconsistent forecast mean')
    return origin, generated


def empty_archive():
    return {'schema_version': 1, 'mode': 'station_last_success', 'model_version': MODEL_VERSION, 'entries': []}


def validate_archive(data, now=None):
    if data.get('schema_version') != 1 or data.get('mode') != 'station_last_success' or data.get('model_version') != MODEL_VERSION or not isinstance(data.get('entries'), list) or len(data['entries']) > 8:
        raise ValueError('Invalid station archive')
    seen = set()
    for entry in data['entries']:
        validate_snapshot(entry, now)
        if len(entry['forecasts']) != 1:
            raise ValueError('Archive entry must contain one station')
        sid = entry['forecasts'][0]['station_id']
        if sid in seen:
            raise ValueError('Duplicate archived station')
        seen.add(sid)


def merge(archive, snapshot, now=None):
    validate_archive(archive, now)
    rank = validate_snapshot(snapshot, now)
    entries = {e['forecasts'][0]['station_id']: e for e in archive['entries']}
    for row in snapshot['forecasts']:
        sid = row['station_id']
        previous = entries.get(sid)
        if previous and rank <= (timestamp(previous['as_of']), timestamp(previous['generated_at'])):
            continue
        keys = ('schema_version', 'mode', 'model_version', 'horizon_hours', 'surge_threshold', 'as_of', 'generated_at')
        record_keys = ('id', 'station_id', 'station_name', 'as_of', 'surge_probability', 'regression_surge_probability', 'reweight_supported', 'mean', 'lower90', 'upper90', 'scenarios', 'weights')
        entries[sid] = {**{k: snapshot[k] for k in keys}, 'forecasts': [{k: row[k] for k in record_keys}]}
    return {**empty_archive(), 'entries': [entries[sid] for sid in STATIONS if sid in entries]}


def read_json(path):
    raw = path.read_bytes()
    if len(raw) > LIMIT:
        raise ValueError('Snapshot exceeds size limit')
    return json.loads(raw.decode('utf-8-sig'))


def write_archive(destination, archive):
    content = (json.dumps(archive, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n').encode('utf-8')
    if len(content) > LIMIT:
        raise ValueError('Archive exceeds size limit')
    if destination.exists() and destination.read_bytes() == content:
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.stations-', suffix='.tmp', dir=destination.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, destination)
    finally:
        Path(name).unlink(missing_ok=True)
    return True


def update(source, destination):
    archive = read_json(destination) if destination.exists() else empty_archive()
    result = merge(archive, read_json(source))
    return write_archive(destination, result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    print('Station archive updated.' if update(args.source, args.destination) else 'Station archive unchanged.')
