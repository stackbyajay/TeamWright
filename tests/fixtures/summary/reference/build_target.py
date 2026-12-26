def minimum(target):
    if type(target) is not int or target < 0:
        raise ValueError('invalid target')
    return target
