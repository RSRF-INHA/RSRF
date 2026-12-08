import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location('station_archive', Path(__file__).resolve().parents[1] / 'scripts/update_station_archive.py')
archive = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(archive)
NOW = datetime(2026, 12, 8, 20, tzinfo=timezone.utc)


def snapshot(ids=None, hour=14):
    stamp = f'2026-12-08T{hour:02}:00:00+09:00'
    names = archive.STATIONS
    ids = list(names) if ids is None else ids
    rows = []
    for sid in ids:
        rows.append(dict(id=f'{sid}-{hour}', station_id=sid, station_name=names[sid], as_of=stamp, surge_probability=.2, regression_surge_probability=.2, reweight_supported=True, mean=[10]*6, lower90=[10]*6, upper90=[10]*6, scenarios=[[10]*6 for _ in range(256)], weights=[1/256]*256))
    return dict(schema_version=1, mode='observational_nowcast', model_version=archive.MODEL_VERSION, horizon_hours=6, surge_threshold=9, as_of=stamp, generated_at=f'2026-12-08T{hour:02}:10:00+09:00', forecasts=rows)


class StationArchiveTests(unittest.TestCase):
    def test_partial_update_preserves_each_station_origin(self):
        before = archive.merge(archive.empty_archive(), snapshot(), NOW)
        after = archive.merge(before, snapshot(list(archive.STATIONS)[3:], 15), NOW)
        self.assertEqual(len(after['entries']), 8)
        self.assertEqual(after['entries'][0]['as_of'], snapshot()['as_of'])
        self.assertEqual(after['entries'][-1]['as_of'], snapshot(hour=15)['as_of'])
        self.assertEqual(before['entries'][-1]['as_of'], snapshot()['as_of'])

    def test_older_snapshot_does_not_roll_back(self):
        before = archive.merge(archive.empty_archive(), snapshot(hour=15), NOW)
        self.assertEqual(archive.merge(before, snapshot(hour=14), NOW), before)

    def test_duplicate_station_rejected(self):
        data = snapshot();data['forecasts'][1] = copy.deepcopy(data['forecasts'][0])
        with self.assertRaises(ValueError):archive.merge(archive.empty_archive(), data, NOW)

    def test_unknown_and_mismatched_station_rejected(self):
        for value in ('unknown', '823613'):
            data = snapshot();data['forecasts'][0]['station_id'] = value
            with self.assertRaises(ValueError):archive.merge(archive.empty_archive(), data, NOW)

    def test_invalid_future_timestamp_and_model_rejected(self):
        for key, value in [('generated_at','2027-01-01T00:00:00Z'),('model_version','unknown'),('as_of','2026-12-08T14:30:00+09:00')]:
            data = snapshot();data[key] = value
            with self.assertRaises(ValueError):archive.merge(archive.empty_archive(), data, NOW)

    def test_invalid_distribution_rejected(self):
        for key, value in [('weights',[0]*256),('mean',[float('nan')]*6),('mean',[12]*6),('lower90',[11]*6),('scenarios',[[10]*6])]:
            data = snapshot();data['forecasts'][0][key] = value
            with self.assertRaises(ValueError):archive.merge(archive.empty_archive(), data, NOW)

    def test_archive_only_contains_public_allowlisted_fields(self):
        data = snapshot();data['private_log'] = 'do not copy';data['forecasts'][0]['debug'] = 'do not copy'
        result = archive.merge(archive.empty_archive(), data, NOW)
        self.assertNotIn('do not copy',json.dumps(result))

    def test_old_forecasts_are_kept_without_becoming_new(self):
        old = snapshot(hour=1)
        result = archive.merge(archive.empty_archive(),old,NOW)
        self.assertEqual(result['entries'][0]['generated_at'],old['generated_at'])

    def test_write_is_idempotent_and_failed_validation_preserves_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);dest=root/'stations.json';src=root/'live.json'
            data=archive.merge(archive.empty_archive(),snapshot(),NOW)
            self.assertTrue(archive.write_archive(dest,data));before=dest.read_bytes();mtime=dest.stat().st_mtime_ns
            self.assertFalse(archive.write_archive(dest,data));self.assertEqual(dest.stat().st_mtime_ns,mtime)
            invalid=snapshot();invalid['forecasts'][0]['mean']=[float('nan')]*6;src.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):archive.update(src,dest)
            self.assertEqual(dest.read_bytes(),before)

    def test_duplicate_archive_entries_rejected(self):
        data=archive.merge(archive.empty_archive(),snapshot(),NOW);data['entries'][1]=data['entries'][0]
        with self.assertRaises(ValueError):archive.validate_archive(data,NOW)


if __name__ == '__main__':
    unittest.main()
