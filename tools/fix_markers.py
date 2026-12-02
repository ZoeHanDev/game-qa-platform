import re
from pathlib import Path

import sys
sys.path.insert(0, "tests")
from conftest import CASE_MAP  # noqa: E402

pat = re.compile(r'@pytest\.mark\.case_id\("([^"]+)"\)')
total = 0

for f in Path("tests").rglob("test_*.py"):
    lines = f.read_text(encoding="utf-8").splitlines()
    changed = False
    last_marker = None
    for i, line in enumerate(lines):
        if pat.search(line):
            last_marker = i
        elif line.startswith("def test_") and last_marker is not None:
            fn = line[4:line.index("(")]
            want = CASE_MAP.get(fn)
            cur = pat.search(lines[last_marker]).group(1)
            if want and cur != want[0]:
                lines[last_marker] = f'@pytest.mark.case_id("{want[0]}")'
                print(f"{f.name}:{last_marker+1} {fn} {cur} -> {want[0]}")
                total += 1
                changed = True
            last_marker = None
    if changed:
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")

print("fixed", total)
