# SPDX-License-Identifier: AGPL-3.0-or-later
# Commercial license available
# © Concepts 1996–2026 Miroslav Šotek. All rights reserved.
# © Code 2020–2026 Miroslav Šotek. All rights reserved.
# ORCID: 0009-0009-3560-0851
# Contact: www.anulum.li | protoscience@anulum.li
# CIRCUIT-CORE — text checks of the commit hooks

"""Run each configured text hook on a sound and on a faulty file."""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def hook(name: str, path: Path) -> int:
    """Return the exit status of a configured hook for one file.

    Parameters
    ----------
    name : str
        Hook identifier in the commit configuration.
    path : pathlib.Path
        File that the hook receives, as from the hook runner.

    Returns
    -------
    int
        Zero when the hook accepts the file.
    """
    configuration = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    entries = {item["id"]: item["entry"] for item in configuration["repos"][0]["hooks"]}
    command = [*shlex.split(entries[name]), str(path)]
    return subprocess.run(command, cwd=ROOT, capture_output=True, timeout=60).returncode


@pytest.mark.parametrize(
    ("name", "file", "sound", "faulty"),
    [
        ("typos", "note.md", "The colour of the centre.\n", "The {us} of the centre.\n"),
        ("typos", "note.py", "# Receive the value.\n", "# {typo} the value.\n"),
        ("markdown", "note.md", "# Title\n\n- item\n", "# Title\n- item\n"),
        ("prose", "note.md", "A measured result.\n", "A seamless result.\n"),
        ("yaml", "note.yaml", "key: true\n", "key: yes\n"),
        ("toml", "note.toml", "key = 1\n", "key   =   1\n"),
        ("shell", "note.sh", '#!/bin/sh\nls "$1"\n', "#!/bin/sh\nls $1\n"),
        ("commit-subject", "message", "fix(core): keep the sign\n", "Keep the sign\n"),
        ("commit-subject", "message", "docs: name the unit\n", "fixup! docs: name the unit\n"),
    ],
)
def test_configured_hook_refuses_the_fault_only(
    tmp_path: Path, name: str, file: str, sound: str, faulty: str
) -> None:
    """Accept a sound file and refuse the same file with one fault.

    Parameters
    ----------
    tmp_path : pathlib.Path
        Fresh directory outside the repository.
    name : str
        Hook identifier.
    file : str
        File name, whose suffix selects the rules.
    sound : str
        Content that the hook must accept.
    faulty : str
        Content with one fault; its misspellings are put together here, so that the hook accepts
        this file.
    """
    path = tmp_path / file
    path.write_text(sound, encoding="utf-8")
    assert hook(name, path) == 0
    path.write_text(faulty.format(us="col" + "or", typo="Rec" + "ieve"), encoding="utf-8")
    assert hook(name, path) != 0
