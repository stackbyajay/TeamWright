"""Review dashboard headline."""


def summarise(statuses):
    if "FAIL" in statuses:
        return "FAIL"
    return "PASS"
