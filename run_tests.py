"""Run the project's unittest suite with the current Python interpreter."""
import faulthandler
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))


def main():
    faulthandler.enable()  # A native crash otherwise ends the run without a trace.
    os.chdir(ROOT)
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    suite = unittest.TestLoader().discover(
        os.path.join(ROOT, "tests"), pattern="Test*.py"
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
