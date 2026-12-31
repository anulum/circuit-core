# SPDX-License-Identifier: AGPL-3.0-or-later
# Commercial license available
# © Concepts 1996–2026 Miroslav Šotek. All rights reserved.
# © Code 2020–2026 Miroslav Šotek. All rights reserved.
# ORCID: 0009-0009-3560-0851
# Contact: www.anulum.li | protoscience@anulum.li
# CIRCUIT-CORE — wire schema validation for the hosted schemas
"""Exercise the schema table, the hosted schemas' golden cases, the offline references and the refusals."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from functools import partial
from pathlib import Path
from typing import cast

import pytest

from core_schemas import (
    EMT_SCHEMA_ID,
    EXIT_INVALID,
    EXIT_UNAVAILABLE,
    EXIT_USAGE,
    EXIT_VALID,
    HOSTED_SCHEMA_IDS,
    MAX_BYTES,
    MAX_DEPTH,
    ROOT,
    SCHEMA_TABLE,
    URI_PREFIX,
    PinnedSchema,
    SchemaIssue,
    SchemaUnavailableError,
    main,
    pinned_bytes,
    validate,
)

SCHEMA_ID = "circuit_core.envelope.v1"
SCHEMA_RELATIVE = SCHEMA_TABLE[SCHEMA_ID].relative
SCHEMA_PATH = ROOT / SCHEMA_RELATIVE
SCHEMA_SHA256 = SCHEMA_TABLE[SCHEMA_ID].sha256
EMT_SCHEMA_RELATIVE = SCHEMA_TABLE[EMT_SCHEMA_ID].relative
EMT_SCHEMA_PATH = ROOT / EMT_SCHEMA_RELATIVE
EMT_SCHEMA_SHA256 = SCHEMA_TABLE[EMT_SCHEMA_ID].sha256
EMT_SCHEMA_URI = URI_PREFIX + EMT_SCHEMA_ID
validate_envelope = partial(validate, SCHEMA_ID)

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
    """Each external ``$ref`` names a table entry the referring schema may use; no entry is unused."""
    used: set[str] = set()
    for schema_id, entry in SCHEMA_TABLE.items():
        text = (ROOT / entry.relative).read_text(encoding="utf-8")
        assert json.loads(text)["$id"] == URI_PREFIX + schema_id
        targets = {
            ref.split("#", 1)[0].removeprefix(URI_PREFIX)
            for ref in re.findall(r'"\$ref": "([^"]+)"', text)
            if not ref.startswith("#")
        }
        assert targets == set(entry.references)
        used |= targets
    assert used | set(HOSTED_SCHEMA_IDS) == set(SCHEMA_TABLE)


def test_the_golden_cases_admit_sixteen_forms_and_refuse_thirty_one() -> None:
    """Every refusal case names the rule it exercises, and the case identifiers are unique."""
    outcomes = [case["expected_schema"] for case in CASES]
    assert outcomes.count("accept") == 16
    assert outcomes.count("refuse") == 31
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
        (b"[" * MAX_BYTES, "limit", "nesting too deep to parse"),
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
    """Copy every pinned schema file of the table into a private repository root.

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
    for entry in SCHEMA_TABLE.values():
        (root / entry.relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / entry.relative, root / entry.relative)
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
    envelope_file.write_bytes(b"[" * MAX_BYTES)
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
        "usage: core_schemas.py SCHEMA_ID FILE",
        "unknown schema id",
        "the record file cannot be read",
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
            str(Path(__file__).resolve().parents[1] / "tools" / "core_schemas.py"),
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


ENTITY_GOLDEN = (
    Path(__file__).parent / "fixtures" / "circuit_core.entity_reference.v1.golden_cases.json"
)
ENTITY_CASES = json.loads(ENTITY_GOLDEN.read_text(encoding="utf-8"))["cases"]


def test_every_hosted_schema_has_its_golden_cases() -> None:
    """Each hosted schema id has a golden file, and the table hosts exactly these schemas."""
    assert HOSTED_SCHEMA_IDS == (
        "circuit_core.envelope.v1",
        "circuit_core.entity_reference.v1",
        "circuit_core.operation_request.v1",
        "circuit_core.admission_record.v1",
        "circuit_core.data_handling_profile.v1",
        "circuit_core.design_view.v1",
        "circuit_core.operation_profile.v1",
        "circuit_core.approval_record.v1",
        "circuit_core.design_loop_autonomy_envelope.v1",
        "circuit_core.system_architecture_and_budget_spec.v1",
    )
    for schema_id in HOSTED_SCHEMA_IDS:
        golden = Path(__file__).parent / "fixtures" / f"{schema_id}.golden_cases.json"
        assert json.loads(golden.read_text(encoding="utf-8"))["schema_id"] == schema_id


@pytest.mark.parametrize("case", ENTITY_CASES, ids=[case["case_id"] for case in ENTITY_CASES])
def test_each_entity_reference_case_yields_exactly_its_expected_issues(
    case: dict[str, object],
) -> None:
    """An admitted entity reference gives no issue, and a refused one gives exactly its issues.

    Parameters
    ----------
    case : dict[str, object]
        One golden case and its expected schema outcome.
    """
    issues = validate("circuit_core.entity_reference.v1", json.dumps(case["input"]).encode())
    expected_issues = cast(list[dict[str, str]], case["expected_issues"])
    expected = tuple(SchemaIssue(**issue) for issue in expected_issues)
    assert issues == expected
    assert (issues == ()) is (case["expected_schema"] == "accept")


def test_the_entity_reference_cases_admit_four_forms_and_refuse_sixteen() -> None:
    """The golden file holds four admitted forms and one refusal per rule."""
    outcomes = [case["expected_schema"] for case in ENTITY_CASES]
    assert (outcomes.count("accept"), outcomes.count("refuse")) == (4, 16)


@pytest.mark.parametrize("schema_id", [EMT_SCHEMA_ID, "circuit_core.unknown.v1"])
def test_an_unhosted_schema_id_is_a_programming_error(schema_id: str) -> None:
    """Validation refuses an id the repository does not host, the vendor copy included.

    Parameters
    ----------
    schema_id : str
        An id outside ``HOSTED_SCHEMA_IDS``.
    """
    with pytest.raises(ValueError, match="not hosted here"):
        validate(schema_id, b"{}")


def test_the_command_line_refuses_the_vendor_schema_id(tmp_path: Path) -> None:
    """The vendor copy is a dependency, not a hosted schema, so its id is a usage error.

    Parameters
    ----------
    tmp_path : Path
        Holds the record file.
    """
    record = tmp_path / "record.json"
    record.write_bytes(b"{}")
    out = io.StringIO()
    assert main([EMT_SCHEMA_ID, str(record)], stdout=out) == EXIT_USAGE
    assert json.loads(out.getvalue()) == {"error": "unknown schema id"}


@pytest.mark.parametrize(("max_bytes", "max_depth"), [(True, 1), (1, True)], ids=["bytes", "depth"])
def test_a_boolean_bound_is_refused(max_bytes: int, max_depth: int) -> None:
    """A boolean is not a bound, although Python counts it as an integer.

    Parameters
    ----------
    max_bytes : int
        The byte bound under test.
    max_depth : int
        The depth bound under test.
    """
    with pytest.raises(ValueError, match="only be tightened"):
        validate(SCHEMA_ID, b"{}", max_bytes=max_bytes, max_depth=max_depth)


@pytest.mark.parametrize(
    "content", [b'{"$id": "urn:gotm:schema:other.v1"}', b"true"], ids=["other-id", "not-object"]
)
def test_a_pinned_schema_that_does_not_name_itself_is_unavailable(
    content: bytes, tmp_path: Path
) -> None:
    """A table entry whose pinned bytes carry another id, or no object, cannot be used.

    Parameters
    ----------
    content : bytes
        The pinned bytes of the stand-in entry.
    tmp_path : Path
        Holds the copied root.
    """
    root = _copied_root(tmp_path)
    stand_in = Path("schemas") / "stand_in.schema.json"
    (root / stand_in).write_bytes(content)
    table = dict(SCHEMA_TABLE)
    table["stand_in.v1"] = PinnedSchema(
        stand_in, hashlib.sha256(content).hexdigest(), (), vendor=True
    )
    with pytest.raises(SchemaUnavailableError, match="does not carry its own schema id"):
        validate(SCHEMA_ID, b"{}", root=root, table=table)


def test_the_command_line_stops_reading_one_byte_beyond_the_bound(tmp_path: Path) -> None:
    """The command line reads at most one byte beyond the bound and does not wait for the end.

    A writer sends one byte more than the bound through a named pipe and keeps it open; a reader
    that waited for the end of the stream would block until the writer is released.

    Parameters
    ----------
    tmp_path : Path
        Holds the named pipe.
    """
    pipe = tmp_path / "record.json"
    os.mkfifo(pipe)
    release = threading.Event()

    def write_and_hold() -> None:
        """Write one byte beyond the bound, then hold the pipe open until released."""
        with pipe.open("wb") as stream:
            stream.write(b" " * (MAX_BYTES + 1))
            stream.flush()
            release.wait(60)

    writer = threading.Thread(target=write_and_hold)
    writer.start()
    out = io.StringIO()
    statuses: list[int] = []
    reader = threading.Thread(
        target=lambda: statuses.append(main([SCHEMA_ID, str(pipe)], stdout=out))
    )
    reader.start()
    reader.join(30)
    stopped_reading = not reader.is_alive()
    release.set()
    reader.join()
    writer.join()
    assert stopped_reading
    assert statuses == [EXIT_INVALID]
    assert json.loads(out.getvalue())["issues"] == [
        {"keyword": "limit", "message": f"more than {MAX_BYTES} bytes", "pointer": ""}
    ]


ALL_GOLDEN = [
    (schema_id, case)
    for schema_id in HOSTED_SCHEMA_IDS
    for case in json.loads(
        (Path(__file__).parent / "fixtures" / f"{schema_id}.golden_cases.json").read_text(
            encoding="utf-8"
        )
    )["cases"]
]


@pytest.mark.parametrize(
    ("schema_id", "case"), ALL_GOLDEN, ids=[f"{sid}:{case['case_id']}" for sid, case in ALL_GOLDEN]
)
def test_every_hosted_golden_case_yields_exactly_its_expected_issues(
    schema_id: str, case: dict[str, object]
) -> None:
    """Every golden case of every hosted schema gives exactly its expected issues.

    Parameters
    ----------
    schema_id : str
        The hosted schema the case belongs to.
    case : dict[str, object]
        One golden case and its expected schema outcome.
    """
    issues = validate(schema_id, json.dumps(case["input"]).encode())
    expected_issues = cast(list[dict[str, str]], case["expected_issues"])
    assert issues == tuple(SchemaIssue(**issue) for issue in expected_issues)
    assert (issues == ()) is (case["expected_schema"] == "accept")
    if case["expected_schema"] == "refuse":
        assert case["rule"]


def test_the_profile_classification_rules_match_the_envelope() -> None:
    """An artefact class classifies exactly as an envelope does, so the two rule sets cannot drift."""
    envelope = json.loads(SCHEMA_PATH.read_bytes())["properties"]["data_classification"]
    profile = SCHEMA_TABLE["circuit_core.data_handling_profile.v1"]
    artefact_class = json.loads((ROOT / profile.relative).read_bytes())["properties"][
        "artefact_classes"
    ]["items"]
    assert artefact_class["allOf"][: len(envelope["allOf"])] == envelope["allOf"]
    for member in ("compartments", "data_class", "compartment_ids", "co_mingling_decision_ref"):
        assert artefact_class["properties"][member] == envelope["properties"][member]


def test_the_model_slot_classification_rules_match_the_envelope() -> None:
    """A model slot classifies exactly as an envelope does, and adds only the refusal of compartment C."""
    envelope = json.loads(SCHEMA_PATH.read_bytes())["properties"]["data_classification"]
    operation = SCHEMA_TABLE["circuit_core.operation_profile.v1"]
    slot = json.loads((ROOT / operation.relative).read_bytes())["properties"]["model_slot"]
    assert slot["allOf"] == [
        *envelope["allOf"],
        {"properties": {"compartments": {"not": {"contains": {"const": "C"}}}}},
    ]
    for member in ("compartments", "data_class", "compartment_ids", "co_mingling_decision_ref"):
        assert slot["properties"][member] == envelope["properties"][member]


def _bare_dollar_positions(pattern: str) -> tuple[int, ...]:
    """Return indices of unescaped ``$`` anchors outside ``[...]`` character classes.

    Parameters
    ----------
    pattern : str
        A regular expression string from a JSON Schema ``pattern`` or ``patternProperties`` key.

    Returns
    -------
    tuple[int, ...]
        Zero-based character offsets of every bare ``$`` anchor.
    """
    positions: list[int] = []
    in_class = False
    class_start = -1
    index = 0
    length = len(pattern)
    while index < length:
        character = pattern[index]
        if character == "\\" and index + 1 < length:
            index += 2
            continue
        if in_class:
            if character == "]" and not (
                index == class_start + 1
                or (index == class_start + 2 and pattern[class_start + 1] == "^")
            ):
                in_class = False
            index += 1
            continue
        if character == "[":
            in_class = True
            class_start = index
            index += 1
            continue
        if character == "$":
            positions.append(index)
        index += 1
    return tuple(positions)


def _schema_patterns(node: object, pointer: str = "") -> list[tuple[str, str]]:
    """Collect every ``pattern`` value and ``patternProperties`` key from a parsed schema AST.

    Parameters
    ----------
    node : object
        The current JSON value in the schema tree.
    pointer : str
        The RFC 6901 pointer leading to ``node``.

    Returns
    -------
    list[tuple[str, str]]
        Pairs of ``(schema_pointer, regex_pattern)`` in traversal order.
    """
    found: list[tuple[str, str]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            escaped = key.replace("~", "~0").replace("/", "~1")
            child_pointer = f"{pointer}/{escaped}"
            if key == "pattern" and isinstance(value, str):
                found.append((child_pointer, value))
            elif key == "patternProperties" and isinstance(value, dict):
                for prop_pattern, prop_schema in value.items():
                    prop_escaped = prop_pattern.replace("~", "~0").replace("/", "~1")
                    prop_pointer = f"{child_pointer}/{prop_escaped}"
                    found.append((prop_pointer, prop_pattern))
                    found.extend(_schema_patterns(prop_schema, prop_pointer))
            else:
                found.extend(_schema_patterns(value, child_pointer))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            found.extend(_schema_patterns(item, f"{pointer}/{idx}"))
    return found


def _bare_dollar_offenders(schema_id: str, schema: object) -> list[tuple[str, str, str]]:
    """Return every pattern in ``schema`` that carries a bare ``$`` anchor.

    Parameters
    ----------
    schema_id : str
        Identifier of the schema under inspection.
    schema : object
        Parsed JSON schema AST.

    Returns
    -------
    list[tuple[str, str, str]]
        Triples ``(schema_id, schema_pointer, pattern)`` for every offending pattern.
    """
    return [
        (schema_id, schema_pointer, pattern)
        for schema_pointer, pattern in _schema_patterns(schema)
        if _bare_dollar_positions(pattern)
    ]


def test_bare_dollar_scanner_distinguishes_anchors_from_literals() -> None:
    """The schema pattern lint catches bare ``$`` anchors while allowing literals and lookaheads."""
    assert _bare_dollar_positions(r"^[a-z]+$") == (7,)
    assert _bare_dollar_positions(r"/owner$") == (6,)
    assert _bare_dollar_positions(r"(a|$)") == (3,)
    assert _bare_dollar_positions(r"^[a-z]+(?![\s\S])") == ()
    assert _bare_dollar_positions(r"^[A-Za-z0-9_$.-]+(?![\s\S])") == ()
    assert _bare_dollar_positions(r"^[]$]+(?![\s\S])") == ()
    assert _bare_dollar_positions(r"^[^]$]+(?![\s\S])") == ()
    assert _bare_dollar_positions(r"^price\$[0-9]+(?![\s\S])") == ()
    synthetic = {
        "patternProperties": {
            r"^bad$": {"pattern": r"^ok(?![\s\S])"},
        },
        "properties": {"name": {"pattern": r"^also_bad$"}},
    }
    assert _bare_dollar_offenders("synthetic.v1", synthetic) == [
        ("synthetic.v1", "/patternProperties/^bad$", r"^bad$"),
        ("synthetic.v1", "/properties/name/pattern", r"^also_bad$"),
    ]


def test_hosted_schemas_contain_no_bare_dollar_anchors() -> None:
    """Every hosted schema anchors string patterns to true end-of-input without bare ``$``."""
    offenders: list[tuple[str, str, str]] = []
    checked = 0
    for schema_id in HOSTED_SCHEMA_IDS:
        entry = SCHEMA_TABLE[schema_id]
        schema = json.loads((ROOT / entry.relative).read_bytes())
        patterns = _schema_patterns(schema)
        checked += len(patterns)
        offenders.extend(_bare_dollar_offenders(schema_id, schema))
    assert checked > 0
    assert offenders == []


def _accept_case(schema_id: str, case_id: str) -> dict[str, object]:
    """Return a deep copy of one accepted golden case for a hosted schema.

    Parameters
    ----------
    schema_id : str
        The hosted schema identifier.
    case_id : str
        The accepted golden case identifier.

    Returns
    -------
    dict[str, object]
        A fresh JSON object matching the schema before mutation.
    """
    golden = Path(__file__).parent / "fixtures" / f"{schema_id}.golden_cases.json"
    cases = json.loads(golden.read_text(encoding="utf-8"))["cases"]
    case = next(c for c in cases if c["case_id"] == case_id)
    assert case["expected_schema"] == "accept"
    return cast(dict[str, object], json.loads(json.dumps(case["input"])))


@pytest.mark.parametrize("ending", ["\n", "\r", "\r\n"], ids=["lf", "cr", "crlf"])
def test_hosted_patterns_refuse_trailing_line_endings(ending: str) -> None:
    """Trailing LF, CR and CRLF are refused on hosted string, suffix and negated patterns.

    Parameters
    ----------
    ending : str
        The trailing line terminator appended to a valid field value.
    """
    envelope_doc = _accept_case("circuit_core.envelope.v1", "baseline-pilot-virtual")
    created = cast(dict[str, object], envelope_doc["created_at_with_quality"])
    created["utc"] = str(created["utc"]) + ending
    utc_issues = validate("circuit_core.envelope.v1", json.dumps(envelope_doc).encode())
    assert any(
        i.pointer == "/created_at_with_quality/utc" and i.keyword == "pattern" for i in utc_issues
    )

    ext_doc = _accept_case("circuit_core.envelope.v1", "baseline-pilot-virtual")
    ext_doc["extensions"] = {f"circuit_flow.note{ending}": "kept"}
    ext_issues = validate("circuit_core.envelope.v1", json.dumps(ext_doc).encode())
    assert any(i.pointer == "/extensions" and i.keyword == "pattern" for i in ext_issues)

    entity_doc = _accept_case("circuit_core.entity_reference.v1", "immutable-with-digest")
    entity_doc["entity_id"] = str(entity_doc["entity_id"]) + ending
    entity_issues = validate("circuit_core.entity_reference.v1", json.dumps(entity_doc).encode())
    assert any(i.pointer == "/entity_id" and i.keyword == "pattern" for i in entity_issues)

    approval_doc = _accept_case("circuit_core.approval_record.v1", "owner-word")
    approver = cast(dict[str, object], approval_doc["approver"])
    approver["role"] = str(approver["role"]) + ending
    approval_issues = validate("circuit_core.approval_record.v1", json.dumps(approval_doc).encode())
    assert any(i.pointer == "/approver/role" and i.keyword == "pattern" for i in approval_issues)

    op_doc = _accept_case("circuit_core.operation_profile.v1", "deterministic-tool")
    bindings = cast(list[dict[str, object]], op_doc["tool_bindings"])
    bindings[0]["spdx_licence"] = str(bindings[0]["spdx_licence"]) + ending
    op_issues = validate("circuit_core.operation_profile.v1", json.dumps(op_doc).encode())
    assert any(
        i.pointer == "/tool_bindings/0/spdx_licence" and i.keyword == "pattern" for i in op_issues
    )

    budget_doc = _accept_case(
        "circuit_core.system_architecture_and_budget_spec.v1", "synchronous-chip"
    )
    blocks = cast(list[dict[str, object]], budget_doc["block_budgets"])
    blocks[0]["area_mm2"] = str(blocks[0]["area_mm2"]) + ending
    budget_issues = validate(
        "circuit_core.system_architecture_and_budget_spec.v1", json.dumps(budget_doc).encode()
    )
    assert any(
        i.pointer == "/block_budgets/0/area_mm2" and i.keyword == "pattern" for i in budget_issues
    )


def test_negated_anchor_patterns_continue_to_refuse_reserved_values() -> None:
    """Replacing parenthesised ``$`` anchors inside ``not`` keeps reserved-name and licence refusals."""
    ext_doc = _accept_case("circuit_core.envelope.v1", "baseline-pilot-virtual")
    ext_doc["extensions"] = {"kind": "shadowed"}
    ext_issues = validate("circuit_core.envelope.v1", json.dumps(ext_doc).encode())
    assert any(i.pointer == "/extensions" and i.keyword == "not" for i in ext_issues)

    op_doc = _accept_case("circuit_core.operation_profile.v1", "deterministic-tool")
    bindings = cast(list[dict[str, object]], op_doc["tool_bindings"])
    bindings[0]["spdx_licence"] = "MIT OR NOASSERTION"
    op_issues = validate("circuit_core.operation_profile.v1", json.dumps(op_doc).encode())
    assert any(
        i.pointer == "/tool_bindings/0/spdx_licence" and i.keyword == "not" for i in op_issues
    )


def test_a_bare_dollar_only_ends_a_pattern_of_the_copied_manifest_schema() -> None:
    """The validator reads a last ``$`` as the end of the text; no pinned pattern has one elsewhere."""
    found = [
        offender
        for schema_id, entry in SCHEMA_TABLE.items()
        for offender in _bare_dollar_offenders(
            schema_id, json.loads((ROOT / entry.relative).read_bytes())
        )
    ]
    assert {schema_id for schema_id, _, _ in found} == {EMT_SCHEMA_ID}
    for _, schema_pointer, pattern in found:
        assert schema_pointer.endswith("/pattern")
        assert _bare_dollar_positions(pattern) == (len(pattern) - 1,)


@pytest.mark.parametrize(
    ("schema_id", "case_id", "pointer"),
    [
        (
            "circuit_core.envelope.v1",
            "baseline-pilot-virtual",
            "/source_refs/0/ref/digest",
        ),
        (
            "circuit_core.envelope.v1",
            "baseline-pilot-virtual",
            "/source_refs/0/ref/byte_length",
        ),
        (
            "circuit_core.approval_record.v1",
            "owner-word",
            "/evidence_summary_ref/ref/digest",
        ),
    ],
)
def test_the_command_line_refuses_a_line_feed_behind_a_copied_pattern(
    schema_id: str, case_id: str, pointer: str, tmp_path: Path
) -> None:
    """A digest or a length with a line feed behind it exits 1, although the copied schema says ``$``.

    Parameters
    ----------
    schema_id : str
        The hosted schema that refers to the copied manifest schema.
    case_id : str
        An accepted golden case of that schema.
    pointer : str
        The text that gets the line feed.
    tmp_path : Path
        Holds the record file.
    """
    golden = Path(__file__).parent / "fixtures" / f"{schema_id}.golden_cases.json"
    cases = json.loads(golden.read_text(encoding="utf-8"))["cases"]
    record = next(case["input"] for case in cases if case["case_id"] == case_id)
    record_file = tmp_path / "record.json"
    record_file.write_text(json.dumps(record), encoding="utf-8")
    assert _run([schema_id, str(record_file)])[0] == EXIT_VALID

    *path, last = pointer[1:].split("/")
    node = record
    for token in path:
        node = node[int(token) if isinstance(node, list) else token]
    node[last] += "\n"
    record_file.write_text(json.dumps(record), encoding="utf-8")
    status, output = _run([schema_id, str(record_file)])
    assert status == EXIT_INVALID
    issues = json.loads(output)["issues"]
    assert {(issue["pointer"], issue["keyword"]) for issue in issues} == {(pointer, "pattern")}
