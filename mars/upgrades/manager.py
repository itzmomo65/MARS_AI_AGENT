"""Safe proposal/apply workflow for MARS code upgrades.

MARS may prepare a patch, but it never edits the active checkout or runs an
arbitrary command. Applying a proposal is an explicit owner action and occurs
in a disposable Git worktree on a dedicated branch.
"""

from __future__ import annotations

import json
import os
import re
import stat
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
_MAX_PATH_LENGTH = 240
_CREDENTIAL_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA|OPENSSH|EC|DSA|PRIVATE) KEY-----"),
    re.compile(r"\b(?:sk|ghp|github_pat|xox[baprs])-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
)


@dataclass(frozen=True)
class UpgradeProposal:
    proposal_id: str
    description: str
    patch_path: str
    workspace: str
    branch: str
    patch_paths: tuple[str, ...] = ()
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
        patch_paths = self._patch_paths(patch_text)
        if len(patch_paths) > _MAX_PATCH_FILES:
            raise UpgradeError("Upgrade patch touches too many paths")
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
        proposal = UpgradeProposal(
            proposal_id, description, str(path / "proposal.patch"), str(workspace), branch, tuple(patch_paths)
        )
        (path / "proposal.json").write_text(json.dumps(asdict(proposal), indent=2) + "\n", encoding="utf-8")
        return proposal

    @classmethod
    def _patch_paths(cls, patch_text: str) -> list[str]:
        paths: set[str] = set()
        for line in patch_text.splitlines():
            values: list[str] = []
            if line.startswith("diff --git "):
                fields = line.split()
                if len(fields) < 4 or not fields[2].startswith("a/") or not fields[3].startswith("b/"):
                    raise UpgradeError("Malformed git diff path header")
                values = [fields[2][2:], fields[3][2:]]
            elif line.startswith("--- ") or line.startswith("+++ "):
                raw = line[4:].split("\t", 1)[0].strip()
                if raw != "/dev/null":
                    values = [raw[2:] if raw[:2] in {"a/", "b/"} else raw]
            elif line.startswith("rename from ") or line.startswith("rename to "):
                values = [line.split(" ", 2)[-1].strip()]
            for value in values:
                path = Path(value)
                if not value or len(value) > _MAX_PATH_LENGTH or "\x00" in value:
                    raise UpgradeError("Invalid patch path")
                if path.is_absolute() or path.drive or ".." in path.parts or value.startswith(("\\\\", "//")):
                    raise UpgradeError("Patch paths must remain inside the repository")
                paths.add(path.as_posix())
        return sorted(paths)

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
        self._validate_filesystem(workspace, proposal.patch_paths)
        credential_hits = self._scan_credentials(workspace, proposal.patch_paths)
        if credential_hits:
            checks["credential_scan"] = {"returncode": 1, "matches": credential_hits}
            report.write_text(json.dumps(checks, indent=2) + "\n", encoding="utf-8")
            self._set_status(proposal, "failed", report)
            raise UpgradeError(f"Credential scan failed; inspect {report}")
        status = self._git(["status", "--porcelain", "--untracked-files=all"], cwd=workspace)
        changed = []
        for line in status.splitlines():
            if len(line) < 4:
                continue
            name = line[3:]
            if " -> " in name:
                name = name.split(" -> ", 1)[-1]
            changed.append(name)
        if set(changed) - set(proposal.patch_paths):
            self._set_status(proposal, "failed", report)
            raise UpgradeError("Validated patch produced a file outside the proposed patch")
        if changed:
            self._git(["add", "--", *proposal.patch_paths], cwd=workspace)
        staged = self._git(["diff", "--cached", "--name-only"], cwd=workspace).splitlines()
        if set(staged) - set(proposal.patch_paths):
            self._set_status(proposal, "failed", report)
            raise UpgradeError("Staged file outside the proposed patch")
        self._git(["commit", "-m", f"MARS upgrade: {proposal.description}"], cwd=workspace)
        return self._set_status(proposal, "validated", report)

    @staticmethod
    def _validate_filesystem(workspace: Path, paths: tuple[str, ...]) -> None:
        mode_summary = subprocess.run(
            ["git", "diff", "--summary"], cwd=workspace, text=True, capture_output=True, check=False
        ).stdout
        if "mode change" in mode_summary or "new mode" in mode_summary or "old mode" in mode_summary:
            raise UpgradeError("Executable/file mode changes are not allowed in upgrade patches")
        root = workspace.resolve()
        for relative in paths:
            raw_target = workspace / relative
            if raw_target.is_symlink():
                raise UpgradeError("Symlink and hardlink files are not allowed in upgrade patches")
            target = raw_target.resolve(strict=False)
            if root not in target.parents and target != root:
                raise UpgradeError("Upgrade path escapes its isolated worktree")
            if target.is_symlink() or (target.exists() and target.is_file() and target.stat().st_nlink > 1):
                raise UpgradeError("Symlink and hardlink files are not allowed in upgrade patches")
            if target.exists() and stat.S_IMODE(target.stat().st_mode) & 0o111:
                raise UpgradeError("Executable file modes are not allowed in upgrade patches")

    @staticmethod
    def _scan_credentials(workspace: Path, paths: tuple[str, ...]) -> list[str]:
        hits: list[str] = []
        for relative in paths:
            target = workspace / relative
            if not target.is_file() or target.stat().st_size > 2 * 1024 * 1024:
                continue
            try:
                text = target.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for pattern in _CREDENTIAL_PATTERNS:
                if pattern.search(text):
                    hits.append(relative)
                    break
        return hits

    def cleanup(self, proposal_id: str) -> UpgradeProposal:
        """Remove only an isolated proposal worktree and branch."""
        proposal = self._read(proposal_id)
        workspace = Path(proposal.workspace).resolve()
        expected = (self._proposal_path(proposal_id) / "worktree").resolve()
        if workspace != expected:
            raise UpgradeError("Proposal worktree path is invalid")
        if workspace.exists():
            self._git(["worktree", "remove", "--force", str(workspace)])
        branches = self._git(["branch", "--list", proposal.branch], cwd=self.repository)
        if branches:
            self._git(["branch", "-D", proposal.branch], cwd=self.repository)
        return self._set_status(proposal, "cleaned")

    def _set_status(self, proposal: UpgradeProposal, status: str, report: Path | None = None) -> UpgradeProposal:
        updated = UpgradeProposal(**{**asdict(proposal), "status": status, "report_path": str(report) if report else proposal.report_path})
        (self._proposal_path(proposal.proposal_id) / "proposal.json").write_text(
            json.dumps(asdict(updated), indent=2) + "\n", encoding="utf-8"
        )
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
