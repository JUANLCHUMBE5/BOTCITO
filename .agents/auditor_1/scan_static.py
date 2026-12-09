import re
import os

files = [
    'backend/signals/institutional_price_action.py',
    'backend/signals/institutional_volume.py',
    'backend/signals/institutional_tracker.py',
    'backend/services/trader.py',
    'backend/services/position_evaluator.py',
    'backend/controllers/web_server.py',
]

suspicious_patterns = [
    (r'mock', 'mock'),
    (r'dummy', 'dummy'),
    (r'stub', 'stub'),
    (r'TODO', 'TODO'),
    (r'FIXME', 'FIXME'),
    (r'NotImplemented', 'NotImplemented'),
]

print("=== STATIC CODE SCAN RESULTS ===")
matches_found = 0
for fpath in files:
    if not os.path.exists(fpath):
        print(f"File not found: {fpath}")
        continue
    with open(fpath, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        for pat, label in suspicious_patterns:
            if re.search(pat, line, re.IGNORECASE):
                print(f"{fpath}:{idx}: [{label}] {stripped}")
                matches_found += 1

print(f"Total occurrences flagged: {matches_found}")
