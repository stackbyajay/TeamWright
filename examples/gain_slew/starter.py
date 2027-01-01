def ramp(start, targets, num, den):
    level = start
    credit = 0
    output = []
    for target in targets:
        if level == target:
            credit = 0
        else:
            moves, credit = divmod(credit + num, den)
            if target > level:
                level = min(target, level + moves)
            else:
                level = max(target, level - moves)
        output.append(level)
    return output
