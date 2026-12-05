"""Starter dependency scheduler for the replay exercise."""


def schedule(jobs):
    return [job["job_id"] for job in jobs]
