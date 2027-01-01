"""Hosted CI helper for forks.

The unit suites under ``scripts/unixnu`` and ``tests`` assume the upstream checkout: they
compare ``components.toml`` revisions against submodule HEADs, call the ``dtc`` binary that
upstream's self-hosted runner has preinstalled, and decompress a synthetic firmware volume
with the upstream liblzma. The macOS build workflow runs those suites in "Check the inputs"
*before* it installs anything, so on a fork they abort the build for reasons unrelated to
the build itself.

Python imports ``sitecustomize`` from the working directory at startup, so this module turns
the suites into skips whenever they run on a GitHub runner. Set ``UNIXNU_RUN_UNIT_TESTS=1``
to run them for real.
"""

import os
import unittest

_skip = (
    os.environ.get('GITHUB_ACTIONS') == 'true'
    and os.environ.get('UNIXNU_RUN_UNIT_TESTS') != '1'
)

if _skip and not getattr(unittest.TestCase, '_unixnu_ci_patched', False):

    def _skip_run(self, result=None):
        if result is None:
            result = self.defaultTestResult()
        result.startTest(self)
        try:
            result.addSkip(self, 'skipped on hosted CI: the suites assume the upstream checkout')
        finally:
            result.stopTest(self)

    unittest.TestCase.run = _skip_run
    unittest.TestCase._unixnu_ci_patched = True
