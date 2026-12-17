import importlib.util
import sys
import unittest
from pathlib import Path

from src import update_versions as uv


ROOT = Path(__file__).resolve().parents[1]


def load_next_tag():
    path = ROOT / '.agents' / 'skills' / 'deploy' / 'scripts' / 'next_tag.py'
    spec = importlib.util.spec_from_file_location('next_tag_for_tests', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TestAppendedBetaOrder(unittest.TestCase):
    def test_beta_builds_follow_their_released_base(self):
        chain = ['v0.14', 'v0.15', 'v0.15beta1', 'v0.15beta2', 'v0.15beta10', 'v0.16']
        for older, newer in zip(chain, chain[1:]):
            self.assertTrue(uv.is_greater_version(newer, older), f'{newer} should be newer than {older}')
            self.assertFalse(uv.is_greater_version(older, newer), f'{older} should be older than {newer}')

    def test_legacy_prereleases_still_sort_before_their_base(self):
        self.assertTrue(uv.is_greater_version('v0.1.4-beta.1', 'v0.1.3'))
        self.assertTrue(uv.is_greater_version('v0.1.4-beta.2', 'v0.1.4-beta.1'))
        self.assertTrue(uv.is_greater_version('v0.1.4', 'v0.1.4-beta.1'))
        self.assertTrue(uv.is_greater_version('v0.15', 'v0.1.4-beta.1'))

    def test_equal_versions_are_not_greater_and_garbage_is_rejected(self):
        self.assertFalse(uv.is_greater_version('v0.15', '0.15'))
        self.assertFalse(uv.is_greater_version('v0.15beta1', '0.15beta01'))
        for invalid in ('', None, 'latest', 'not-a-version', 15):
            self.assertFalse(uv.is_greater_version(invalid, 'v0.15'))
            self.assertFalse(uv.is_greater_version('v0.15beta1', invalid))

    def test_sort_puts_newest_test_builds_first(self):
        tags = ['v0.15', 'v0.15beta2', 'v0.15beta10', 'v0.15beta1', 'v0.16', 'notes']
        self.assertEqual(
            uv.sort_version_tags(tags),
            ['v0.16', 'v0.15beta10', 'v0.15beta2', 'v0.15beta1', 'v0.15'],
        )

    def test_install_patches_pyappify_relation_and_entry_order(self):
        import pyappify
        from pyappify import package_update, versions

        names = (
            (pyappify, 'is_greater_version'),
            (versions, 'is_greater_version'),
            (versions, 'sort_version_tags'),
            (package_update, 'is_greater_version'),
            (package_update, 'sort_version_tags'),
        )
        originals = [(obj, name, getattr(obj, name)) for obj, name in names]
        was_installed = uv._installed
        try:
            uv._installed = False
            uv.install_update_versions()
            self.assertEqual(package_update._relation('v0.15beta1', 'v0.15'), 'newer')
            self.assertEqual(package_update._relation('v0.15', 'v0.15beta1'), 'older')
            self.assertEqual(package_update._relation('v0.15beta2', 'v0.15beta1'), 'newer')
            self.assertEqual(package_update._relation('v0.15beta1', 'v0.15beta1'), 'current')
            entries = package_update._entries(
                {
                    'v0.15': ['stable'],
                    'v0.15beta1': ['first test'],
                    'v0.15beta2': ['second test'],
                    'v0.15beta10': ['tenth test'],
                },
                'v0.15',
                10,
            )
            self.assertEqual(
                [entry['version'] for entry in entries],
                ['v0.15beta10', 'v0.15beta2', 'v0.15beta1', 'v0.15'],
            )
            self.assertEqual(entries[0]['relation'], 'newer')
            self.assertEqual(entries[-1]['relation'], 'current')
            self.assertEqual(versions.version_tag_key('v0.15beta1')[4], 2)
            self.assertFalse(versions.is_release_version('v0.15beta1'))
            self.assertTrue(versions.is_release_version('v0.15'))
        finally:
            for obj, name, original in originals:
                setattr(obj, name, original)
            uv._installed = was_installed


class TestNextTag(unittest.TestCase):
    def setUp(self):
        self.next_tag = load_next_tag()

    def test_beta_keeps_latest_stable_number_and_increments(self):
        tags = ['v0.1.0', 'v0.1.2', 'v0.1.3', 'v0.1.4-beta.1', 'v0.15']
        self.assertEqual(self.next_tag.next_tag('beta', tags), 'v0.15beta1')
        self.assertEqual(self.next_tag.next_tag('beta', tags + ['v0.15beta1']), 'v0.15beta2')
        self.assertEqual(
            self.next_tag.next_tag('beta', tags + ['v0.15beta1', 'v0.15beta2', 'v0.15beta9']),
            'v0.15beta10',
        )

    def test_age_of_beta_does_not_bump_the_base_version(self):
        tags = ['v0.15', 'v0.15beta1', 'v0.15beta2', 'v0.17beta5']
        self.assertEqual(self.next_tag.next_tag('beta', tags), 'v0.15beta3')

    def test_three_part_stable_tags_are_supported_too(self):
        self.assertEqual(self.next_tag.next_tag('beta', ['v0.1.5']), 'v0.1.5beta1')
        self.assertEqual(self.next_tag.next_tag('beta', ['v0.1.5', 'v0.1.5beta1']), 'v0.1.5beta2')
        self.assertEqual(self.next_tag.next_tag('release', ['v0.1.5beta2', 'v0.1.5']), 'v0.1.6')

    def test_next_release_uses_the_stable_format(self):
        self.assertEqual(self.next_tag.next_tag('release', ['v0.15', 'v0.15beta3']), 'v0.16')
        self.assertEqual(self.next_tag.next_tag('release', ['v0.15beta3', 'v0.16']), 'v0.17')

    def test_stable_tag_is_required(self):
        with self.assertRaises(ValueError):
            self.next_tag.next_tag('beta', ['v0.15beta1', 'v0.1.4-beta.1'])


if __name__ == '__main__':
    unittest.main()
