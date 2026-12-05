"""Schedule the frozen local job graph in a stable dependency order."""


def schedule(jobs):
    pending = {job["job_id"]: set(job["dependency_ids"]) for job in jobs}
    if len(pending) != len(jobs) or any(not deps <= pending.keys() for deps in pending.values()):
        raise ValueError("Job identities or references are invalid")
    completed = []
    while pending:
        ready = sorted(job for job, deps in pending.items() if not deps)
        if not ready:
            raise ValueError("Dependency cycle")
        for job in ready:
            pending.pop(job)
            completed.append(job)
        for deps in pending.values():
            deps.difference_update(ready)
    return completed
