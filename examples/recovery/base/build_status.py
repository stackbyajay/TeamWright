def summarize(results):
    passed = results.count("PASS")
    failed = results.count("FAIL")
    return ("FAIL" if failed else "PASS", passed, failed, results.count("SKIP"))
