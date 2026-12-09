import re
import os

frontend_dir = 'frontend/src'
suspicious_patterns = [
    (r'mock', 'mock'),
    (r'dummy', 'dummy'),
    (r'stub', 'stub'),
    (r'TODO', 'TODO'),
    (r'FIXME', 'FIXME'),
]

print("=== FRONTEND STATIC SCAN RESULTS ===")
matches_found = 0
for root, dirs, files in os.walk(frontend_dir):
    for file in files:
        if file.endswith(('.ts', '.tsx', '.js', '.jsx')):
            fpath = os.path.join(root, file)
            with open(fpath, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            for idx, line in enumerate(lines, 1):
                stripped = line.strip()
                for pat, label in suspicious_patterns:
                    if re.search(pat, line, re.IGNORECASE):
                        print(f"{fpath}:{idx}: [{label}] {stripped}")
                        matches_found += 1

print(f"Total frontend occurrences flagged: {matches_found}")
