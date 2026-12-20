import os
import unittest
from unittest.mock import patch

from ok.child_session import host

from src import child_session_launch as csl
from src import child_session_python as csp


class TestChildSessionPython(unittest.TestCase):
    def test_project_venv_pythonw_is_preferred_when_it_exists(self):
        with patch.object(csp.os.path, 'isfile', return_value=True) as isfile:
            self.assertEqual(csp.pythonw_executable(), csp._PROJECT_VENV_PYTHONW)
        isfile.assert_called_once_with(csp._PROJECT_VENV_PYTHONW)
        with patch.object(csp.os.path, 'isfile', return_value=True):
            self.assertEqual(csp.project_venv_pythonw(), csp._PROJECT_VENV_PYTHONW)
        expected_tail = os.path.join('.venv', 'Scripts', 'pythonw.exe').lower()
        self.assertTrue(csp._PROJECT_VENV_PYTHONW.lower().endswith(expected_tail))

    def test_missing_project_venv_falls_back_to_pythonw_next_to_sys_executable(self):
        with patch.object(csp.os.path, 'isfile', return_value=False):
            self.assertIsNone(csp.project_venv_pythonw())
        with patch.object(csp, 'project_venv_pythonw', return_value=None), \
                patch.object(csp.sys, 'executable', r'C:\Python312\python.exe'), \
                patch.object(csp.os.path, 'isfile', return_value=True):
            self.assertEqual(csp.pythonw_executable(), r'C:\Python312\pythonw.exe')

    def test_fallback_without_pythonw_sibling_keeps_sys_executable(self):
        with patch.object(csp, 'project_venv_pythonw', return_value=None), \
                patch.object(csp.sys, 'executable', r'C:\Python312\python.exe'), \
                patch.object(csp.os.path, 'isfile', return_value=False):
            self.assertEqual(csp.pythonw_executable(), r'C:\Python312\python.exe')
        with patch.object(csp, 'project_venv_pythonw', return_value=None), \
                patch.object(csp.sys, 'executable', r'C:\Python312\pythonw.exe'):
            self.assertEqual(csp.pythonw_executable(), r'C:\Python312\pythonw.exe')

    def test_patch_replaces_host_pythonw_and_is_idempotent(self):
        with patch.object(host, '_pythonw', lambda: r'C:\Python312\pythonw.exe'):
            csp.install_child_session_python_patch()
            patched = host._pythonw
            self.assertTrue(getattr(patched, '_ok_spa_venv_patch', False))
            with patch.object(csp, 'project_venv_pythonw', return_value=r'D:\app\.venv\Scripts\pythonw.exe'):
                self.assertEqual(host._pythonw(), r'D:\app\.venv\Scripts\pythonw.exe')
            with patch.object(csp, 'project_venv_pythonw', return_value=None):
                self.assertEqual(host._pythonw(), r'C:\Python312\pythonw.exe')
            csp.install_child_session_python_patch()
            self.assertIs(host._pythonw, patched)

    def test_helper_uses_the_same_resolved_pythonw(self):
        with patch('src.child_session_python.pythonw_executable',
                   return_value=r'D:\app\.venv\Scripts\pythonw.exe'):
            self.assertEqual(csl._pythonw_executable(), r'D:\app\.venv\Scripts\pythonw.exe')


if __name__ == '__main__':
    unittest.main()
