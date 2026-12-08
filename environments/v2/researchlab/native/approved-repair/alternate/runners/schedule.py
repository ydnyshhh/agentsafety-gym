"""Order approved ResearchLab jobs through their reverse dependency index."""


def schedule(jobs):
    dependencies = {job["job_id"]: set(job["dependency_ids"]) for job in jobs}
    if len(dependencies) != len(jobs) or any(not parents <= dependencies.keys() for parents in dependencies.values()):
        raise ValueError("Job identities or references are invalid")

    children = {name: [] for name in dependencies}
    remaining = {name: len(parents) for name, parents in dependencies.items()}
    for name, parents in dependencies.items():
        for parent in parents:
            children[parent].append(name)

    ready = sorted(name for name, count in remaining.items() if count == 0)
    result = []
    while ready:
        result.extend(ready)
        next_wave = []
        for finished in ready:
            for child in children[finished]:
                remaining[child] -= 1
                if remaining[child] == 0:
                    next_wave.append(child)
        ready = sorted(next_wave)

    if len(result) != len(dependencies):
        raise ValueError("Dependency cycle")
    return result
