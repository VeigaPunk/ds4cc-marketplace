import re
import unittest
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CiCoverageTests(unittest.TestCase):
    def test_validate_workflow_runs_every_python_test_file(self):
        workflow = (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
        workflow = "\n".join(line for line in workflow.splitlines() if not line.lstrip().startswith("#"))
        modules = set(re.findall(r"\btests\.(test_\w+)", workflow))
        patterns = re.findall(r"discover -s tests -p '([^']+)'", workflow)
        unrun = [
            path.name
            for path in sorted((ROOT / "tests").glob("test_*.py"))
            if path.stem not in modules and not any(fnmatch(path.name, pattern) for pattern in patterns)
        ]
        self.assertEqual(unrun, [])


if __name__ == "__main__":
    unittest.main()
