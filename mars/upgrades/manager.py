"""Safe proposal/apply workflow for MARS code upgrades.

MARS may prepare a patch, but it never edits the active checkout or runs an
arbitrary command. Applying a proposal is an explicit owner action and occurs
in a disposable Git worktree on a dedicated branch.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from mars.paths import application_data_dir


_ID = re.compile(r"^[0-9a-f]{12}$")
_SAFE_COMMANDS = {
    "compile": ["python", "-m", "compileall", "-q", "mars"],
    "tests": ["python", "-m", "pytest", "-q"],
}
_MAX_PATCH_BYTES = 1_000_000
_MAX_PATCH_FILES = 100


@dataclass(frozen=True)
class UpgradeProposal:
    proposal_id: str
    description: str
    patch_path: str
    workspace: str
    branch: str
    status: str = "proposed"
    report_path: str | None = None


class UpgradeError(RuntimeError):
    pass


class UpgradeManager:
    """Create and validate explicit code-change proposals safely."""

    def __init__(self, repository: str | Path | None = None) -> None:
        self.repository = self._repo_root(Path(repository or Path.cwd()))
        self.root = application_data_dir().parent / "upgrade-proposals"
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _repo_root(path: Path) -> Path:
        path = path.resolve()
        for candidate in (path, *path.parents):
            if (candidate / ".git").exists():
                return candidate
        raise UpgradeError("MARS repository could not be located")

    def _proposal_path(self, proposal_id: str) -> Path:
        if not _ID.fullmatch(proposal_id):
            raise UpgradeError("Invalid upgrade proposal id")
        path = self.root / proposal_id
        if not path.is_dir():
            raise UpgradeError(f"Unknown upgrade proposal: {proposal_id}")
        return path

    def _read(self, proposal_id: str) -> UpgradeProposal:
        path = self._proposal_path(proposal_id) / "proposal.json"
        return UpgradeProposal(**json.loads(path.read_text(encoding="utf-8")))

    def propose(self, description: str, patch_text: str) -> UpgradeProposal:
        description = description.strip()
        if not description or len(description) > 500:
            raise UpgradeError("A short upgrade description is required")
        if not patch_text.startswith("diff --git "):
            raise UpgradeError("Only a unified git diff may be proposed")
        if len(patch_text.encode("utf-8")) > _MAX_PATCH_BYTES:
            raise UpgradeError("Upgrade patch is too large")
        diff_files = [line for line in patch_text.splitlines() if line.startswith("diff --git ")]
        if not diff_files or len(diff_files) > _MAX_PATCH_FILES:
            raise UpgradeError("Upgrade patch must contain between 1 and 100 files")
        for line in patch_text.splitlines():
            if line.startswith(("diff --git a/", "--- a/", "+++ b/")):
                name = line.split(" ", 2)[-1].strip()
                name = name[2:] if name[:2] in {"a/", "b/"} else name
                if Path(name).is_absolute() or ".." in Path(name).parts:
                    raise UpgradeError("Patch paths must remain inside the repository")
        proposal_id = uuid.uuid4().hex[:12]
        path = self.root / proposal_id
        workspace = path / "worktree"
        branch = f"mars/upgrade/{proposal_id}"
        path.mkdir(parents=True)
        try:
            self._git(["worktree", "add", "-b", branch, str(workspace), "HEAD"])
        except Exception:
            path.rmdir()
            raise
        (path / "proposal.patch").write_text(patch_text, encoding="utf-8", newline="\n")
        proposal = UpgradeProposal(proposal_id, description, str(path / "proposal.patch"), str(workspace), branch)
        (path / "proposal.json").write_text(json.dumps(asdict(proposal), indent=2) + "\n", encoding="utf-8")
        return proposal

    def _git(self, args: list[str], cwd: Path | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=cwd or self.repository, text=True, capture_output=True)
        if result.returncode:
            raise UpgradeError((result.stderr or result.stdout).strip() or "Git operation failed")
        return result.stdout.strip()

    def inspect(self, proposal_id: str) -> str:
        proposal = self._read(proposal_id)
        return Path(proposal.patch_path).read_text(encoding="utf-8")

    def apply(self, proposal_id: str) -> UpgradeProposal:
        proposal = self._read(proposal_id)
        if proposal.status != "proposed":
            raise UpgradeError(f"Proposal is already {proposal.status}")
        workspace = Path(proposal.workspace)
        patch = Path(proposal.patch_path)
        self._git(["apply", "--check", str(patch)], cwd=workspace)
        self._git(["apply", str(patch)], cwd=workspace)
        checks = {"diff_check": self._run(["git", "diff", "--check"], workspace)}
        checks["compile"] = self._run(_SAFE_COMMANDS["compile"], workspace)
        if (workspace / "tests").exists():
            checks["tests"] = self._run(_SAFE_COMMANDS["tests"], workspace)
        if (workspace / "desktop" / "frontend" / "package.json").exists():
            checks["frontend"] = self._run(["npm", "--prefix", "desktop/frontend", "run", "build"], workspace)
        report = self._proposal_path(proposal_id) / "validation.json"
        report.write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
        if any(item["returncode"] for item in checks.values()):
            failed = UpgradeProposal(**{**asdict(proposal), "status": "failed", "report_path": str(report)})
            (self._proposal_path(proposal_id) / "proposal.json").write_text(json.dumps(asdict(failed), indent=2) + "\n", encoding="utf-8")
            raise UpgradeError(f"Validation failed; inspect {report}")
        changed = self._git(["diff", "--name-only"], cwd=workspace).splitlines()
        if any(not name or Path(name).is_absolute() or ".." in Path(name).parts for name in changed):
            raise UpgradeError("Validated patch produced an unsafe path")
        if changed:
            self._git(["add", "--", *changed], cwd=workspace)
        self._git(["commit", "-m", f"MARS upgrade: {proposal.description}"], cwd=workspace)
        updated = UpgradeProposal(**{**asdict(proposal), "status": "validated", "report_path": str(report)})
        (self._proposal_path(proposal_id) / "proposal.json").write_text(json.dumps(asdict(updated), indent=2) + "\n", encoding="utf-8")
        return updated

    @staticmethod
    def _run(command: list[str], cwd: Path) -> dict[str, object]:
        try:
            result = subprocess.run(command, cwd=cwd, text=True, capture_output=True, timeout=900)
        except subprocess.TimeoutExpired as error:
            return {"command": command, "returncode": 124, "stdout": str(error.stdout or "")[-4000:], "stderr": "validation timed out"}
        return {"command": command, "returncode": result.returncode, "stdout": result.stdout[-4000:], "stderr": result.stderr[-4000:]}

    def list(self) -> list[UpgradeProposal]:
        return [self._read(path.name) for path in self.root.iterdir() if path.is_dir() and _ID.fullmatch(path.name)]
