"""Latest job state as shown in the review queue."""


def latest_status(job_id, events):
    result = None
    for source, sequence, status in events:
        if source == job_id:
            result = status
    return result
