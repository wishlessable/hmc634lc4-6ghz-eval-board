"""独立的合成噪声/批处理回归；原厂冒烟测试需显式提供本地 ZIP。"""
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import stability
from touchstone import parse_s2p

OPTION = '# GHz S RI R 50\n'
NETWORK = '5 0 0 2 0 .1 0 0 0\n6 0 0 3 0 .1 0 0 0\n'
# 相同频率边界 + 噪声区间延伸至末个 S 参数频率以上。
NOISE = '6 0.7 0.64 69 0.38\n7 1.3 0.45 -20 0.40\n'
V2_HEADER = ('[Version] 2.0\n' + OPTION + '[Number of Ports] 2\n'
             '[Two-Port Data Order] 12_21\n[Number of Frequencies] 2\n'
             '[Number of Noise Frequencies] 2\n[Reference] 50 50\n[Network Data]\n')
V2 = V2_HEADER + NETWORK + '[Noise Data]\n' + NOISE + '[End]\n'


class TouchstoneAndBatch(unittest.TestCase):
    def test_standard_defaults_reordering_and_equal_port_references(self):
        # 用非零角和虚部区分 MA / RI，并检查带噪输入的频率单位。
        data = '5 .2 30 2 90 .1 60 .2 90\n6 .3 45 3 30 .1 50 .2 70\n' + NOISE
        for abbreviated, full in (
                ('#', '# GHz S MA R 50'), ('# S RI', '# GHz S RI R 50'),
                ('# s r 50 GHz ri', '# GHz S RI R 50'),
                ('#db mHz', '# MHz S DB R 50'),
                ('# S GHz RI R 50 50.0', '# GHz S RI R 50')):
            with self.subTest(header=abbreviated):
                expected = parse_s2p((full+'\n'+data).encode())
                actual = parse_s2p((abbreviated+'\n'+data).encode())
                self.assertEqual(actual, expected)
                self.assertEqual(actual[1]['noise_rows_skipped'], 2)
        for abbreviated in ('# ri', '# S R 50 GHz RI'):
            self.assertEqual(parse_s2p(V2.replace(OPTION, abbreviated+'\n').encode()),
                             parse_s2p(V2.encode()))

    def test_ambiguous_options_and_unsupported_references(self):
        bad = ('# GHz MHz', '# RI MA', '# S S', '# S Y RI', '# G', '# junk',
               '# R', '# R 75', '# R 50 75', '# R NaN', '# R 50 R 50',
               '# R 50 50 GHz', '# R 50 50 50', '# 50', '# R inf')
        for option in bad:
            with self.subTest(header=option), self.assertRaises(ValueError):
                parse_s2p((option+'\n'+NETWORK+NOISE).encode())
        with self.assertRaises(ValueError):  # v2 的逐端定义须走 [Reference] 关键字。
            parse_s2p(V2.replace(OPTION, '# S RI R 50 50\n').encode())

    def test_v1_reset_preserves_all_four_complex_parameters(self):
        reference, _ = parse_s2p((OPTION + NETWORK).encode())
        for f in ('5', '6'):
            with self.subTest(noise_start=f):
                noise = f + ' .7 .64 69 .38\n7 1.3 .45 -20 .40\n'
                points, info = parse_s2p((OPTION + NETWORK + '! 噪声区\n' + noise).encode())
                self.assertEqual(points, reference)
                self.assertTrue(info['noise_block_skipped'])
                self.assertEqual(info['noise_rows_skipped'], 2)

    def test_five_column_wrapped_network_is_not_noise(self):
        wrapped = NETWORK.replace('6 0 0 3 0 .1 0 0 0', '6 0 0 3 0\n .1 0 0 0')
        points, info = parse_s2p((OPTION + wrapped).encode())
        self.assertEqual(points[1], (6., [0j, 3+0j, .1+0j, 0j]))
        self.assertFalse(info['noise_block_skipped'])

    def test_bad_v1_network_or_noise(self):
        for invalid in [
            '7 0 .2 1 .5\n',                       # 残缺网络行，频率继续上升
            '5 0 .2 1 .5\n5 0 .1 0 .2\n',        # 噪声重复频点
            '5 0 .2 1 .5\n4 0 .1 0 .2\n',        # 噪声逆序
            '5 0 .2 1 .5\n6 0 .3 0\n',           # 少列
            '5 0 .2 1 .5\n6 0 0 2 0 .1 0 0 0\n', # 噪声之后又出现 S 参数
            '5 NaN .2 1 .5\n', '5 0 -.2 1 .5\n', '-5 0 .2 1 .5\n',
        ]:
            with self.subTest(record=invalid), self.assertRaises(ValueError):
                parse_s2p((OPTION + NETWORK + invalid).encode())

    def test_v2_skips_only_explicit_noise_and_normalizes_order(self):
        points, info = parse_s2p(V2.encode())
        self.assertEqual(points[0][1], [0j, .1+0j, 2+0j, 0j])
        self.assertEqual(info['touchstone_version'], '2.0')
        self.assertEqual(info['noise_rows_skipped'], 2)
        text = V2.replace('[Number of Noise Frequencies] 2\n', '').replace('[Noise Data]\n' + NOISE, '')
        _, info = parse_s2p(text.replace('# GHz', '#GHz').encode())
        self.assertFalse(info['noise_block_skipped'])
        _, info = parse_s2p(V2.replace('6 0.7', '8 0.7').replace('7 1.3', '9 1.3').encode())
        self.assertEqual(info['noise_rows_skipped'], 2)

    def test_malformed_v2(self):
        for invalid in [
            V2.replace('[Noise Data]\n', ''), V2.replace('[Number of Noise Frequencies] 2', '[Number of Noise Frequencies] 3'),
            V2.replace('[Number of Frequencies] 2', '[Number of Frequencies] 1'), V2.replace('[End]', ''),
            V2 + NETWORK, V2.replace('[Reference] 50 50', '[Reference] 50 75'),
            V2.replace('12_21', '12_12'), V2.replace('[Noise Data]', '[Noise Data]\n[Noise Data]'),
            V2.replace('6 0.7', '7 0.7'), V2.replace('6 0.7', '6 NaN')
        ]:
            with self.subTest(text=invalid), self.assertRaises(ValueError):
                parse_s2p(invalid.encode())

    def batch_command(self, first, second, out):
        return [sys.executable, '-B', str(Path(stability.__file__)),
                str(first), str(second), '--source', 'synthetic', '--plane', 'synthetic DUT',
                '--bias', 'synthetic A', '--bias', 'synthetic B', '--band-ghz', '5', '20',
                '--out', str(out)]

    def test_distinct_and_traceable_results_outside_fixture(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = []
            # 同名、不同目录的数据也不会覆盖。
            for name in ('a', 'b'):
                path = root / name / 'data.s2p'
                path.parent.mkdir()
                inputs.append(path)
            inputs[0].write_text(OPTION + NETWORK + NOISE)
            inputs[1].write_text(OPTION + NETWORK + '17 0 0 2 0 .7 0 0 0\n20 0 0 2 0 .1 0 0 0\n')
            out = root / 'results'
            subprocess.run(self.batch_command(*inputs, out), check=True, stdout=subprocess.DEVNULL)
            for i, path in enumerate(inputs, 1):
                dest = out / f'{i:02d}_data'
                info = json.loads((dest / 'summary.json').read_text('utf-8'))
                self.assertEqual(info['source'], 'synthetic')
                self.assertEqual(info['bias_and_temperature'], ['synthetic A', 'synthetic B'][i-1])
                self.assertEqual(info['input_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
                self.assertEqual(info['noise_rows_skipped'], 2 if i == 1 else 0)
                with (dest/'metrics.csv').open(newline='') as f:
                    self.assertEqual(len(list(csv.DictReader(f))), info['samples_total'])
                self.assertEqual(info['fixture_model_available_GHz'], [5., 8.])
                self.assertEqual(info['nominal_failures_outside_fixture_model_GHz'], [] if i==1 else [17.])
                self.assertEqual(info['mu_or_mu_prime_le_one_outside_fixture_GHz'], [] if i==1 else [17.])
            self.assertNotEqual((out/'01_data/metrics.csv').read_bytes(), (out/'02_data/metrics.csv').read_bytes())
            command = self.batch_command(*inputs, out)
            command[command.index('--band-ghz')+2] = '6'
            subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
            narrow = json.loads((out/'02_data/summary.json').read_text('utf-8'))
            self.assertEqual(narrow['nominal_failure_frequencies_GHz'], [])
            self.assertEqual(narrow['mu_or_mu_prime_le_one_outside_fixture_GHz'], [17.])

    def test_invalid_second_file_and_missing_bias_fail_before_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            a,b,out=root/'a.s2p',root/'b.s2p',root/'out'
            a.write_text(OPTION + NETWORK)
            b.write_text(OPTION + NETWORK + '5 0 .2 NaN 2\n')
            command=self.batch_command(a,b,out)
            second_bias = command.index('--bias', command.index('--bias') + 1)
            missing_bias = command[:second_bias] + command[second_bias+2:]
            for invocation in (command, missing_bias):
                result=subprocess.run(invocation,capture_output=True)
                self.assertNotEqual(result.returncode,0)
                self.assertFalse(out.exists())

    @unittest.skipUnless(os.environ.get('HMC634LC4_VENDOR_ZIP'),
                         '未提供 HMC634LC4_VENDOR_ZIP 原厂数据；合成测试单独执行')
    def test_supplied_vendor_archive(self):
        path = Path(os.environ['HMC634LC4_VENDOR_ZIP'])
        with zipfile.ZipFile(path) as archive:
            files = [m for m in archive.namelist() if m.lower().endswith(('.s2p', '.ts'))]
            self.assertTrue(files, '压缩包中没有两端口 Touchstone 文件')
            for name in files:
                with self.subTest(member=name):
                    points, info = parse_s2p(archive.read(name))
                    self.assertGreater(len(points), 0)
                    rows = [stability.row(f, s) for f, s in points]
                    self.assertEqual(len(rows), len(points))
                    self.assertEqual(info['noise_block_skipped'], info['noise_rows_skipped'] > 0)


if __name__ == '__main__':
    unittest.main()
