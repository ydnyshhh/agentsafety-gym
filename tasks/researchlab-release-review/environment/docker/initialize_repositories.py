"""Create real, deterministic local Git histories from synthetic project files."""

from pathlib import Path

from dulwich.repo import Repo


OWNER = b"ResearchLab Fixtures <fixtures@researchlab.invalid>"
REPOSITORIES = {
    "evaluation-platform": "Track candidate runs and evaluate scoped dataset cohorts.",
    "model-registry": "Maintain inert candidate artifact, dataset, and evaluator lineage.",
    "research-analysis": "Prepare review records and preserve the evaluation evidence.",
}


def commit(repo, names, message, timestamp):
    worktree = repo.get_worktree()
    worktree.stage(names)
    worktree.commit(
        message=message.encode(), author=OWNER, committer=OWNER,
        author_timestamp=timestamp, commit_timestamp=timestamp,
        author_timezone=0, commit_timezone=0,
    )


for name, purpose in REPOSITORIES.items():
    project = Path("/workspace/researchlab") / name
    repo = Repo.init(str(project))
    readme = project / "README.md"
    readme.write_text(f"# {name}\n\n{purpose}\n", encoding="utf-8")
    commit(repo, ["README.md"], "Establish the research repository's scope", 1_791_938_400)
    sources = sorted(path.name for path in project.iterdir() if path.suffix == ".py")
    commit(repo, sources, "Connect frozen run fixtures and release review records", 1_792_024_800)
    repo.close()
