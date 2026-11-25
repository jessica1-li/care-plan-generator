"""Versioned prompts stored as files.

Layout:
    prompts/<name>/<version>/system.txt   system prompt (template)
    prompts/<name>/<version>/user.txt     user message (template)

Templates use ${variable} placeholders (Python string.Template), so literal
braces in a prompt (e.g. JSON examples) need no escaping. A literal "$" is
written as "$$".
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.yaml"

_VERSION_RE = re.compile(r"^v\d+$")  # v1, v2, ... (also blocks paths like "../x")


def load_config(path=CONFIG_PATH):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass(frozen=True)
class RenderedPrompt:
    """What was actually sent to the LLM, plus where it came from."""

    name: str
    version: str
    sha256: str  # hash of the template files: detects edits to a released version
    system: str
    user: str

    @property
    def label(self):
        return f"{self.name}@{self.version}#{self.sha256[:8]}"


class PromptManager:
    def __init__(self, config=None):
        self.config = config or load_config()
        self.root = BASE_DIR / self.config["prompts"]["dir"]

    def list_versions(self, name):
        """All versions of a prompt, oldest first (v2 before v10)."""
        folder = self.root / name
        if not folder.is_dir():
            raise ValueError(f"Unknown prompt '{name}' (no folder {folder})")
        versions = [p.name for p in folder.iterdir() if p.is_dir() and _VERSION_RE.match(p.name)]
        return sorted(versions, key=lambda v: int(v[1:]))

    def active_version(self, name):
        """The version config.yaml marks as active for this prompt."""
        try:
            return self.config["prompts"][name]["active_version"]
        except KeyError:
            raise ValueError(f"No active_version for prompt '{name}' in config.yaml") from None

    def load(self, name, version=None):
        """Read a version's template files. Default: the active version."""
        version = version or self.active_version(name)
        if version not in self.list_versions(name):
            raise ValueError(
                f"Prompt '{name}' has no version '{version}'. "
                f"Available: {', '.join(self.list_versions(name))}"
            )
        folder = self.root / name / version
        system = (folder / "system.txt").read_text(encoding="utf-8")
        user = (folder / "user.txt").read_text(encoding="utf-8")
        sha = hashlib.sha256(f"{system}\0{user}".encode("utf-8")).hexdigest()
        return name, version, sha, system, user

    def render(self, name, variables, version=None):
        """Fill in ${variables}. A missing variable is an error, not a silent blank."""
        name, version, sha, system, user = self.load(name, version)
        try:
            return RenderedPrompt(
                name=name,
                version=version,
                sha256=sha,
                system=Template(system).substitute(variables).strip(),
                user=Template(user).substitute(variables).strip(),
            )
        except KeyError as e:
            raise ValueError(f"Prompt {name}@{version} needs variable {e}") from None
