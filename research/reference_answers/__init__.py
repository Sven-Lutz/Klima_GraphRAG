"""Source-bound DRAFT reference answers and blinded review packets (Workstream E).

Everything produced here is an AI draft (``label_status = AI_DRAFT_UNVERIFIED``,
``human_gold = false``). Drafts are deterministic lexical candidates bound to exact source
spans; they help independent human reviewers *verify* evidence instead of reconstructing it.
They are never reference labels, qrels or gold, and no answer-quality metric may be computed
from them without the independent two-reviewer process of docs/paper/HUMAN_REVIEW_PROTOCOL.md.

Outputs containing source excerpts are written only below ``generated/reference-drafts/``
(git-ignored, private, LOCAL_RESEARCH_ONLY).
"""

from __future__ import annotations

from pathlib import Path

LABEL_STATUS = "AI_DRAFT_UNVERIFIED"
PRIVATE_ROOT = Path("generated") / "reference-drafts"
REPO_ROOT = Path(__file__).resolve().parents[2]


def is_private_output(path: Path, repo_root: Path = REPO_ROOT) -> bool:
    """True if ``path`` lies inside ``<repo_root>/generated/reference-drafts``."""
    root = (repo_root / PRIVATE_ROOT).resolve()
    target = Path(path).resolve()
    return target == root or root in target.parents


def require_private_output(path: Path, repo_root: Path = REPO_ROOT) -> Path:
    if not is_private_output(path, repo_root):
        raise SystemExit(
            f"refusing to write source excerpts outside {repo_root / PRIVATE_ROOT}: {path}"
        )
    return Path(path)
