def count(text):
    return sum(row.strip() == 'PASS' for row in text.splitlines())
