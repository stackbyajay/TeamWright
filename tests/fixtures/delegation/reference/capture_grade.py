def accepted(clips, missing, limits):
    max_clips, max_missing = limits
    return clips <= max_clips and missing <= max_missing
