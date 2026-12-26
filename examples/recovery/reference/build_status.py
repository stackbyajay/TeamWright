def summarize(results):
    passed = results.count("PASS")
    failed = results.count("FAIL")
    status = "FAIL" if failed else "PASS" if passed else "BLOCKED"
    return status, passed, failed, results.count("SKIP")
