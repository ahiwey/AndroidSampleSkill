"""Local-only fixtures for full-board coverage, exported artwork and state review."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile
import zlib

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from check_ui_coverage import check


def sample(color):
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data)))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', 4, 4, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress((b'\x00' + color * 4) * 4))
            + chunk(b'IEND', b''))


class CoverageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'notes.md').write_text('已确认锁定状态', encoding='utf-8')
        (self.root / 'design.png').write_bytes(sample(b'\x01\x02\x03'))
        (self.root / 'icon@3x.png').write_bytes(sample(b'\x00\xff\x10'))
        (self.root / 'Tile.kt').write_text('setImageResource(R.mipmap.lock)', encoding='utf-8')
        self.res = 'app/src/demo/res/mipmap-xxxhdpi/lock.png'
        (self.root / self.res).parent.mkdir(parents=True)
        (self.root / self.res).write_bytes((self.root / 'icon@3x.png').read_bytes())
        (self.root / 'shot.png').write_bytes(sample(b'\x01\x02\x04'))
        self.asset = {'source': 'icon@3x.png', 'res': self.res, 'binding': 'Tile.kt',
                      'scale': 3, 'size': '4px raw, View 1.33dp'}
        self.page = {'id': 'screen:locked', 'design': 'design.png', 'binding': 'Tile.kt',
                     'screenshot': 'shot.png', 'review': 'Lock visible and centered',
                     'difference': '锁定状态', 'assets': [self.asset]}
        self.ledger = {'pages': [self.page], 'differences': 'notes.md'}
        self.ids = [self.page['id']]

    def run_check(self):
        return check(self.ledger, self.ids, self.root, 'mipmap-xxxhdpi')

    def test_valid_ledger_needs_real_assets_and_scope(self):
        self.assertEqual(self.run_check(), {'expected': 1, 'documented': 1, 'gaps': {}})
        with self.assertRaises(ValueError):
            check(self.ledger, [], self.root)
        with self.assertRaises(ValueError):
            check(self.ledger, self.ids * 2, self.root)
        self.ledger['pages'] = []
        self.assertIn('missing page', self.run_check()['gaps'][self.ids[0]])

    def test_another_state_cannot_use_the_same_frame(self):
        self.ids.append('screen:unlocked')
        self.assertIn('missing page', self.run_check()['gaps'][self.ids[1]])
        self.ledger['pages'].append(dict(self.page, id=self.ids[1]))
        self.assertEqual(self.run_check()['documented'], 0)
        (self.root / 's2.png').write_bytes(sample(b'\x01\x05\x08'))
        self.ledger['pages'][1]['screenshot'] = 's2.png'
        self.assertEqual(self.run_check()['documented'], 2)
        self.ledger['pages'].append(self.page)
        self.assertIn('duplicate page', self.run_check()['gaps'][self.ids[0]])

    def test_review_pending_and_differences(self):
        for entry in [dict(pending='blocked'), dict(design=''), dict(binding='test.kt'),
                      dict(review='PASS'), dict(review=''), dict(difference='uncharted'),
                      dict(screenshot=[]), dict(screenshot='notes.md'), dict(screenshot='design.png'),
                      dict(assets=[])]:
            with self.subTest(entry=entry):
                self.ledger['pages'] = [dict(self.page, **entry)]
                self.assertTrue(self.run_check()['gaps'])
        self.ledger['pages'] = [dict(self.page, assets=[], no_assets='system text only')]
        self.assertFalse(self.run_check()['gaps'])

    def test_checks_each_asset_and_export_scale(self):
        for change in [dict(source='missing.png'), dict(source='shot.png'),
                       dict(source=self.res), dict(scale=4), dict(scale=None), dict(size='')]:
            with self.subTest(change=change):
                self.page['assets'] = [self.asset, dict(self.asset, **change)]
                self.assertIn('asset[1]', self.run_check()['gaps'][self.ids[0]][0])
        self.assertTrue(check(self.ledger, self.ids, self.root, 'drawable-xxhdpi')['gaps'])

    def test_commented_preview_or_substring_reference_does_not_count(self):
        for reference in ('// R.mipmap.lock', '/* R.mipmap.lock */', '"R.mipmap.lock"',
                          'R.mipmap.locked', 'R.drawable.lock'):
            (self.root / 'Tile.kt').write_text(reference)
            self.assertTrue(self.run_check()['gaps'])
        xml = self.root / 'image.xml'
        self.asset['binding'] = xml.name
        xml.write_text('<v xmlns:t="http://schemas.android.com/tools" t:src="@mipmap/lock"/>')
        self.assertTrue(self.run_check()['gaps'])
        xml.write_text('<v src="@mipmap/lock"/>')
        self.assertFalse(self.run_check()['gaps'])

    def test_zip_source_and_freshness(self):
        with ZipFile(self.root / 'slices.zip', 'w') as archive:
            archive.write(self.root / 'icon@3x.png', '组 1@3x(1).png')
        self.asset['source'] = 'slices.zip!组 1@3x(1).png'
        self.assertFalse(self.run_check()['gaps'])
        os.utime(self.root / 'shot.png', (100, 100))
        self.assertTrue(check(self.ledger, self.ids, self.root, fresh=True)['gaps'])
        self.asset['source'] = 'slices.zip!missing.png'
        self.assertTrue(self.run_check()['gaps'])

    def test_recheck_requires_findings_in_the_right_frame(self):
        def gaps():
            return check(self.ledger, self.ids, self.root, recheck=True)['gaps']
        self.assertTrue(gaps())
        row = dict(region='Header', expected='Bold label', observed='Regular after switching back',
                   frame='shot.png', status='matched')
        self.page['checks'] = [row]
        self.assertFalse(gaps())
        for key, value in [('observed', '通过'), ('frame', 'other.png'), ('status', 'pending'),
                           ('status', 'runtime'), ('status', 'accepted'), ('region', ''), ('expected', None)]:
            with self.subTest(key=key, value=value):
                self.page['checks'] = [{**row, key: value}]
                self.assertTrue(gaps())
        self.page['checks'] = [row, row]
        self.assertTrue(gaps())
        self.page['checks'] = [{**row, 'status': 'retained'}]
        self.assertTrue(gaps())  # A page-level exception cannot cover arbitrary regions.
        self.page['checks'][0]['difference'] = '已确认锁定状态'
        del self.page['difference']
        self.assertFalse(gaps())
        for log in ('已撤销', '已确认锁定状态\n已确认锁定状态'):
            (self.root / 'notes.md').write_text(log, encoding='utf-8')
            self.assertTrue(gaps())

    def test_only_open_choices_are_grouped_across_states(self):
        def report():
            return check(self.ledger, self.ids, self.root, recheck=True)
        row = dict(region='Button', expected='Edit entry unspecified', observed='Has back arrow',
                   frame='shot.png', status='pending', resolution='decision',
                   issue_id='U1', lookup='v3 and notes cover sign-up only', question='Close or go back?')
        self.page['checks'] = [row, dict(row, region='Fix', resolution='fix'),
                               dict(row, region='Motion', status='runtime')]
        self.ids.append('other')
        (self.root / 's2.png').write_bytes(sample(b'\x10\x05\x08'))
        other = dict(row, frame='s2.png', thread_id='T7')
        self.ledger['pages'].append(dict(self.page, id='other', screenshot='s2.png', checks=[other]))
        result = report()
        self.assertEqual(result['documented'], 0)
        self.assertEqual(list(result['decisions']), ['U1'])
        issue = result['decisions']['U1']
        self.assertEqual([r['page'] for r in issue['regions']], self.ids)
        self.assertEqual(issue['thread_id'], 'T7')
        other['question'] = 'Different issue?'
        self.assertTrue(report()['decisions']['U1']['conflict'])
        other['issue_id'] = 'U2'
        self.assertEqual(len(report()['decisions']), 2)
        del row['lookup']
        self.assertNotIn('U1', report()['decisions'])
        del other['resolution']
        self.assertNotIn('decisions', report())
        self.assertIn('checks[0] specify fix or decision', report()['gaps']['other'])

    def test_shared_background_invalidates_old_screenshot(self):
        import os
        self.page['dependencies'] = ['background.xml']
        self.assertTrue(self.run_check()['gaps'])
        shared = self.root / 'background.xml'
        shared.write_text('<shape/>', encoding='utf-8')
        future = (self.root / 'shot.png').stat().st_mtime + 60
        os.utime(shared, (future, future))
        self.assertFalse(self.run_check()['gaps'])
        report = check(self.ledger, self.ids, self.root, fresh=True)
        self.assertIn('frame predates inputs', report['gaps'][self.ids[0]])

    def test_cli_distinguishes_incomplete_from_invalid(self):
        cli = [sys.executable, '-B', '-X', 'utf8', str(SCRIPTS / 'check_ui_coverage.py'),
               'audit.json', '--inventory', 'index.json']
        (self.root / 'audit.json').write_text(json.dumps(self.ledger))
        for ids, expected in [(self.ids, 0), (self.ids + ['forgotten'], 1), ([], 2)]:
            (self.root / 'index.json').write_text(json.dumps(ids))
            proc = subprocess.run(cli, capture_output=True, cwd=self.root)
            self.assertEqual(proc.returncode, expected, proc.stderr)


if __name__ == '__main__':
    unittest.main()
