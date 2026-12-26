def parse_results(text):
    results = []
    for line in text.splitlines():
        label = line.strip()
        if not label:
            continue
        if label not in ("PASS", "FAIL", "SKIP"):
            raise ValueError("unknown check result")
        results.append(label)
    return tuple(results)
