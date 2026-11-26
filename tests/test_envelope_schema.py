# SPDX-License-Identifier: AGPL-3.0-or-later
# Commercial license available
# © Concepts 1996–2026 Miroslav Šotek. All rights reserved.
# © Code 2020–2026 Miroslav Šotek. All rights reserved.
# ORCID: 0009-0009-3560-0851
# Contact: www.anulum.li | protoscience@anulum.li
# CIRCUIT-CORE — common envelope wire schema validation
"""Exercise the pinned envelope schema, its offline EMT reference, its golden cases and the refusals."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from envelope_schema import (
    EMT_SCHEMA_PATH,
    EMT_SCHEMA_RELATIVE,
    EMT_SCHEMA_SHA256,
    EMT_SCHEMA_URI,
    EXIT_INVALID,
    EXIT_UNAVAILABLE,
    EXIT_USAGE,
    EXIT_VALID,
    MAX_BYTES,
    MAX_DEPTH,
    SCHEMA_ID,
    SCHEMA_PATH,
    SCHEMA_RELATIVE,
    SCHEMA_SHA256,
    SchemaIssue,
    SchemaUnavailableError,
    main,
    pinned_bytes,
    validate_envelope,
)

GOLDEN = Path(__file__).parent / "fixtures" / f"{SCHEMA_ID}.golden_cases.json"
CASES = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
EXPECTED: dict[str, tuple[SchemaIssue, ...]] = {
    case["case_id"]: tuple(SchemaIssue(**issue) for issue in case["expected_issues"])
    for case in CASES
}


def _case(case_id: str) -> bytes:
    """Return one golden case's input bytes.

    Parameters
    ----------
    case_id : str
        The case's identifier in the golden cases.

    Returns
    -------
    bytes
        The case input.
    """
    case = next(case for case in CASES if case["case_id"] == case_id)
    return json.dumps(case["input"]).encode()


def test_both_schema_files_are_the_pinned_bytes() -> None:
    """The envelope schema and the EMT manifest copy hash to their pins and are what they claim to be."""
    envelope = SCHEMA_PATH.read_bytes()
    emt = EMT_SCHEMA_PATH.read_bytes()
    assert hashlib.sha256(envelope).hexdigest() == SCHEMA_SHA256
    assert hashlib.sha256(emt).hexdigest() == EMT_SCHEMA_SHA256
    assert json.loads(envelope)["$id"] == f"urn:gotm:schema:{SCHEMA_ID}"
    assert json.loads(emt)["$id"] == EMT_SCHEMA_URI
    assert EMT_SCHEMA_URI + "#/properties/source_ref" in envelope.decode("utf-8")
    assert "source_ref" in json.loads(emt)["properties"]


def test_every_reference_target_is_a_pinned_dependency_id() -> None:
    """Each ``$ref`` is local or names a pinned dependency by its own ``$id`` (EMT's binding rule)."""
    references = re.findall(r'"\$ref": "([^"]+)"', SCHEMA_PATH.read_text(encoding="utf-8"))
    external = {ref.split("#", 1)[0] for ref in references if not ref.startswith("#")}
    assert references
    assert external == {json.loads(EMT_SCHEMA_PATH.read_bytes())["$id"]}


def test_the_golden_cases_admit_fifteen_forms_and_refuse_twenty_seven() -> None:
    """Every refusal case names the rule it exercises, and the case identifiers are unique."""
    outcomes = [case["expected_schema"] for case in CASES]
    assert outcomes.count("accept") == 15
    assert outcomes.count("refuse") == 27
    assert len({case["case_id"] for case in CASES}) == len(CASES)
    assert all(case["rule"] for case in CASES)


@pytest.mark.parametrize("case", CASES, ids=[case["case_id"] for case in CASES])
def test_each_golden_case_yields_exactly_its_expected_issues(case: dict[str, object]) -> None:
    """An ``accept`` case gives no issue, and a ``refuse`` case gives exactly the issues it names.

    Parameters
    ----------
    case : dict[str, object]
        One golden case and its expected schema outcome.
    """
    case_id = str(case["case_id"])
    issues = validate_envelope(_case(case_id))
    assert issues == EXPECTED[case_id]
    assert (issues == ()) is (case["expected_schema"] == "accept")


def test_every_refusal_case_states_at_least_one_issue() -> None:
    """A refusal case's expectation is never empty, and an accepted case's always is."""
    for case in CASES:
        assert (EXPECTED[case["case_id"]] == ()) is (case["expected_schema"] == "accept")


def test_schema_issues_carry_no_text_from_the_envelope() -> None:
    """A refused member's name and value appear in the pointer at most, never in a message."""
    document = json.loads(_case("baseline-pilot-virtual"))
    document["zz-envelope-member-zz"] = "zz-envelope-value-zz"
    document["envelope_schema"] = "zz-envelope-id-zz"
    issues = validate_envelope(json.dumps(document).encode())
    assert {issue.keyword for issue in issues} == {"additionalProperties", "const"}
    assert all("zz-" not in issue.message for issue in issues)


def test_a_wrong_source_reference_is_refused_through_the_emt_reference() -> None:
    """A source entry is checked against the pinned EMT source reference, resolved offline."""
    document = json.loads(_case("baseline-pilot-virtual"))
    document["source_refs"][0]["ref"] = "not a source reference"
    issues = validate_envelope(json.dumps(document).encode())
    assert any(issue.pointer == "/source_refs/0/ref" for issue in issues)


def test_an_unknown_member_is_located() -> None:
    """A refusal names the keyword and the location it applies to."""
    issues = validate_envelope(_case("unknown-top-member"))
    assert any(issue.keyword == "additionalProperties" for issue in issues)


_UNSAFE = "an integer outside the IEEE 754 safe range"


@pytest.mark.parametrize(
    ("data", "keyword", "message"),
    [
        (b"\xff", "json", "the bytes are not UTF-8"),
        (b"\xed\xa0\x80", "json", "the bytes are not UTF-8"),
        (b"{", "json", "the bytes are not exactly one JSON value"),
        (b"\xef\xbb\xbf{}", "json", "the bytes are not exactly one JSON value"),
        (b'{"a": 1, "a": 2}', "json", "an object member name repeats"),
        (b'{"a": NaN}', "json", "NaN and Infinity are not JSON"),
        (b'{"a": -Infinity}', "json", "NaN and Infinity are not JSON"),
        (b'{"a": "\\ud800"}', "json", "a string holds a lone surrogate"),
        (b'{"\\udc00": 1}', "json", "a string holds a lone surrogate"),
        (b'{"a": 9007199254740992}', "limit", _UNSAFE),
        (b'{"a": -9007199254740992}', "limit", _UNSAFE),
        (b"1" + b"0" * 5000, "limit", _UNSAFE),
        (b'{"a": 1e400}', "limit", "a number outside the binary64 range"),
        (b'{"a": -1e400}', "limit", "a number outside the binary64 range"),
        (b"[" * 70 + b"]" * 70, "limit", "nesting deeper than 64"),
        (b"[" * 100_000, "limit", "nesting too deep to parse"),
    ],
    ids=[
        "not-utf8",
        "encoded-surrogate",
        "truncated",
        "byte-order-mark",
        "repeated-member",
        "nan",
        "negative-infinity",
        "lone-surrogate-value",
        "lone-surrogate-name",
        "above-safe",
        "below-safe",
        "beyond-conversion",
        "overflow",
        "negative-overflow",
        "too-deep",
        "beyond-parser-depth",
    ],
)
def test_input_the_schema_cannot_see_is_one_authored_root_issue(
    data: bytes, keyword: str, message: str
) -> None:
    """Input that is not strict, bounded JSON is one root issue in authored words; nothing raises.

    Parameters
    ----------
    data : bytes
        The refused input.
    keyword : str
        The expected keyword, ``json`` or ``limit``.
    message : str
        The expected authored message.
    """
    assert validate_envelope(data) == (SchemaIssue("", keyword, message),)


def test_values_within_the_bounds_reach_schema_validation() -> None:
    """Booleans, null, the safe integer limits and finite numbers raise no json or limit issue."""
    data = b'{"a": true, "b": 9007199254740991, "c": -9007199254740991, "d": 1.5e300, "e": null}'
    issues = validate_envelope(data)
    assert issues
    assert all(issue.keyword not in ("json", "limit") for issue in issues)


@pytest.mark.parametrize(
    ("max_bytes", "max_depth"),
    [(0, 1), (MAX_BYTES + 1, 1), (1, 0), (1, MAX_DEPTH + 1)],
    ids=["no-bytes", "more-bytes", "no-depth", "more-depth"],
)
def test_the_bounds_may_only_be_tightened(max_bytes: int, max_depth: int) -> None:
    """A bound that is not positive or that loosens the default is a programming error.

    Parameters
    ----------
    max_bytes : int
        The byte bound passed.
    max_depth : int
        The depth bound passed.
    """
    with pytest.raises(ValueError, match="only be tightened"):
        validate_envelope(b"{}", max_bytes=max_bytes, max_depth=max_depth)


def test_a_tightened_depth_applies() -> None:
    """A caller may lower the depth bound."""
    assert validate_envelope(b"[[1]]", max_depth=2) == (
        SchemaIssue("", "limit", "nesting deeper than 2"),
    )


def test_an_oversized_envelope_is_refused_before_parsing() -> None:
    """An envelope above the byte bound is refused without being parsed."""
    assert validate_envelope(b"{}", max_bytes=1) == (SchemaIssue("", "limit", "more than 1 bytes"),)


def _copied_root(tmp_path: Path) -> Path:
    """Copy the two pinned schema files into a private repository root.

    Parameters
    ----------
    tmp_path : Path
        The private directory.

    Returns
    -------
    Path
        The copied root.
    """
    root = tmp_path / "root"
    for relative, source in (
        (SCHEMA_RELATIVE, SCHEMA_PATH),
        (EMT_SCHEMA_RELATIVE, EMT_SCHEMA_PATH),
    ):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, root / relative)
    return root


def test_an_exact_copy_of_the_schemas_validates_the_same(tmp_path: Path) -> None:
    """A root holding byte-identical copies admits the same envelope.

    Parameters
    ----------
    tmp_path : Path
        Holds the copied root.
    """
    assert validate_envelope(_case("baseline-pilot-virtual"), root=_copied_root(tmp_path)) == ()


def test_a_changed_pinned_schema_is_unavailable(tmp_path: Path) -> None:
    """A copy of the envelope schema with one changed byte is refused before any envelope is read.

    Parameters
    ----------
    tmp_path : Path
        Holds the copied root with the changed schema.
    """
    root = _copied_root(tmp_path)
    (root / SCHEMA_RELATIVE).write_bytes(SCHEMA_PATH.read_bytes() + b"\n")
    with pytest.raises(SchemaUnavailableError, match="differs from its pinned digest"):
        validate_envelope(_case("baseline-pilot-virtual"), root=root)


def test_a_missing_pinned_schema_is_unavailable(tmp_path: Path) -> None:
    """A schema file that cannot be read is unavailable.

    Parameters
    ----------
    tmp_path : Path
        A directory without the file.
    """
    with pytest.raises(SchemaUnavailableError, match="cannot be read"):
        pinned_bytes(tmp_path / "absent.json", SCHEMA_SHA256)


def _run(arguments: list[str], root: Path | None = None) -> tuple[int, str]:
    """Run the command line and capture its output.

    Parameters
    ----------
    arguments : list[str]
        The command-line arguments.
    root : Path | None
        Another repository root, or None for this repository.

    Returns
    -------
    tuple[int, str]
        The exit status and the printed output.
    """
    out = io.StringIO()
    status = main(arguments, stdout=out) if root is None else main(arguments, stdout=out, root=root)
    printed = out.getvalue()
    assert printed.endswith("\n") and printed.count("\n") == 1
    canonical = json.dumps(json.loads(printed), sort_keys=True, separators=(",", ":"))
    assert printed == canonical + "\n"
    return status, printed


def test_the_command_line_reports_a_valid_envelope(tmp_path: Path) -> None:
    """A valid envelope exits 0 with canonical JSON naming no issue.

    Parameters
    ----------
    tmp_path : Path
        Holds the envelope file.
    """
    envelope_file = tmp_path / "envelope.json"
    envelope_file.write_bytes(_case("baseline-pilot-virtual"))
    status, output = _run([SCHEMA_ID, str(envelope_file)])
    assert status == EXIT_VALID
    assert json.loads(output) == {"issues": [], "schema_id": SCHEMA_ID, "valid": True}


def test_the_command_line_reports_an_invalid_envelope(tmp_path: Path) -> None:
    """An invalid envelope exits 1 and lists its located issues.

    Parameters
    ----------
    tmp_path : Path
        Holds the envelope file.
    """
    envelope_file = tmp_path / "envelope.json"
    envelope_file.write_bytes(_case("missing-extensions"))
    status, output = _run([SCHEMA_ID, str(envelope_file)])
    assert status == EXIT_INVALID
    outcome = json.loads(output)
    assert outcome["valid"] is False
    assert outcome["issues"] == [
        {"keyword": "required", "message": 'lacks "extensions"', "pointer": ""}
    ]


def test_the_command_line_refuses_nesting_beyond_the_parser_as_invalid(tmp_path: Path) -> None:
    """Input nested beyond what the parser can follow exits 1 with one limit issue, not a crash.

    Parameters
    ----------
    tmp_path : Path
        Holds the envelope file.
    """
    envelope_file = tmp_path / "envelope.json"
    envelope_file.write_bytes(b"[" * 100_000)
    status, output = _run([SCHEMA_ID, str(envelope_file)])
    assert status == EXIT_INVALID
    assert json.loads(output)["issues"] == [
        {"keyword": "limit", "message": "nesting too deep to parse", "pointer": ""}
    ]


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["-h"],
        [SCHEMA_ID, "envelope.json", "extra"],
        ["other.schema.v1", "envelope.json"],
        [SCHEMA_ID, "absent.json"],
    ],
    ids=["no-arguments", "no-help", "extra-argument", "unknown-schema", "unreadable-file"],
)
def test_the_command_line_refuses_a_usage_error(arguments: list[str], tmp_path: Path) -> None:
    """Missing or extra arguments, a help request, another schema id or an unreadable file exit 2.

    Parameters
    ----------
    arguments : list[str]
        The arguments, relative to a private directory.
    tmp_path : Path
        The private directory.
    """
    located = [str(tmp_path / a) if a.endswith(".json") else a for a in arguments]
    status, output = _run(located)
    assert status == EXIT_USAGE
    assert json.loads(output)["error"] in {
        "usage: envelope_schema.py SCHEMA_ID FILE",
        "unknown schema id",
        "the envelope file cannot be read",
    }


def test_the_command_line_reports_an_unavailable_schema(tmp_path: Path) -> None:
    """A changed EMT manifest copy exits 3.

    Parameters
    ----------
    tmp_path : Path
        Holds the copied root with the changed EMT manifest copy, and the envelope.
    """
    root = _copied_root(tmp_path)
    emt = root / EMT_SCHEMA_RELATIVE
    emt.write_bytes(emt.read_bytes().replace(b"claims", b"claimz", 1))
    envelope_file = tmp_path / "envelope.json"
    envelope_file.write_bytes(_case("baseline-pilot-virtual"))
    status, output = _run([SCHEMA_ID, str(envelope_file)], root=root)
    assert status == EXIT_UNAVAILABLE
    assert "pinned digest" in json.loads(output)["error"]


def test_the_tool_runs_as_a_program(tmp_path: Path) -> None:
    """Run as a program, the tool validates an envelope file and exits with its status.

    Parameters
    ----------
    tmp_path : Path
        Holds the envelope file.
    """
    envelope_file = tmp_path / "envelope.json"
    envelope_file.write_bytes(_case("baseline-pilot-virtual"))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "run",
            "--branch",
            "--parallel-mode",
            "--source=tools",
            str(Path(__file__).resolve().parents[1] / "tools" / "envelope_schema.py"),
            SCHEMA_ID,
            str(envelope_file),
        ],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == EXIT_VALID, result.stderr
    assert json.loads(result.stdout)["valid"] is True
