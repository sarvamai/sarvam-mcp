"""Compare our hand-written enums with Sarvam's published API specs. Never uses the network.

Reads the vendored specs in ``upstream/``, or the folder in ``SARVAM_SPEC_DIR`` when that is set.
What to do when this fails: CONTRIBUTING.md, "When the upstream spec check fails".
"""

from __future__ import annotations

import ast
import functools
import hashlib
import importlib
import json
import os
import shutil
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Annotated, Any, Literal, get_args, get_origin

import pytest

from sarvam_mcp.code import _data
from sarvam_mcp.tools import stt, tts

REPO = Path(__file__).resolve().parents[1]
VENDORED = REPO / "upstream"
TOOLS_DIR = REPO / "src" / "sarvam_mcp" / "tools"

OPENAPI = "openapi.json"
ASYNCAPI = "asyncapi.json"
VOICES = "code._data.SPEAKERS_BY_MODEL"  # a table, not a Literal: the voices of all models together

# Our enum (module in tools/ + name) -> its schema under components/schemas in the spec.
OPENAPI_SCHEMAS = {
    "_common.LanguageCode": "Sarvam_Model_API_SpeechToTextLanguage",
    "_common.TtsLanguageCode": "Sarvam_Model_API_TextToSpeechLanguage",
    "_common.TtsModel": "Sarvam_Model_API_TextToSpeechModel",
    "_common.SarvamLLM": "SarvamModelIds",
    "_common.ChatModel": "V2ModelIds",
    "_common.TranslateMode": "Sarvam_Model_API_TranslateMode",
    "_common.OutputScript": "Sarvam_Model_API_TransliterateMode",
    "_common.NumeralsFormat": "Sarvam_Model_API_NumeralsFormat",
    "_common.SpeakerGender": "Sarvam_Model_API_TranslateSpeakerGender",
    "_chat_models.V2ChatModel": "ResponsesModelIds",
    "chat_v2.V2Effort": "ReasoningEffort",
    "llm.ReasoningEffort": "ReasoningEffort",
    "responses.ResponsesEffort": "ResponseReasoningEffort",
    "dictate.DictateLanguage": "DictateLanguageCode",
    "dictate.DictateMode": "DictateMode",
    "dictate.StylePreset": "DictateStylePreset",
    "document_translate.Genre": "Sarvam_Document_Translation_API_DocumentGenre",
    "dubbing.ExportOption": "Sarvam_Creative_API_DubbingExportOption",
    "dubbing.PacePreset": "Sarvam_Creative_API_DubbingPacePreset",
    "dubbing.Register": "Sarvam_Creative_API_DubbingRegister",
    "stt.SttModel": "Sarvam_Model_API_SpeechToTextModel",
    "stt.SttMode": "Sarvam_Model_API_Mode",
    "stt.TimestampGranularity": "Sarvam_Model_API_TimestampGranularity",
    "stt.InputAudioCodec": "Sarvam_Model_API_InputAudioCodec",
    "translate.TranslateModel": "Sarvam_Model_API_TranslateModel",
    "tts.SampleRate": "Sarvam_Model_API_SpeechSampleRate",
    "tts.OutputCodec": "TextToSpeechOutputAudioCodec",
    "vision.ParseFormat": "DocAiV1JobParsePostRequestBodyContentMultipartFormDataSchemaOutputFormat",
    "vision.DocumentContent": "DocAiV1JobParsePostRequestBodyContentMultipartFormDataSchemaContentType",
    "vision.ExtractFormat": "DocAiV1JobExtractPostRequestBodyContentMultipartFormDataSchemaOutputFormat",
    "vision.ExtractMode": "DocAiV1JobExtractPostRequestBodyContentMultipartFormDataSchemaMode",
    "voice_cloning.CloneLanguage": "Sarvam_Model_API_VoiceCloningLanguage",
    "voice_cloning.CloneCodec": "Sarvam_Model_API_VoiceCloningOutputAudioCodec",
    "voice_cloning.CloneRate": "Sarvam_Model_API_SpeechSampleRate",
    VOICES: "Sarvam_Model_API_TextToSpeechSpeaker",
}
ASYNCAPI_SCHEMAS = {
    "stt.RealtimeModel": "speechToTextRealtimeStreaming_model",
    "stt.StreamType": "speechToTextRealtimeStreaming_stream_type",
    "tts.StreamSampleRate": "ChannelsTextToSpeechStreamingMessagesConfigureConnectionDataSpeechSampleRate",
}
# Further schemas of enums above that another API also uses.
MORE_SCHEMAS = [
    ("_common.TtsModel", ASYNCAPI, "textToSpeechStreaming_model"),
    ("_common.TtsModel", ASYNCAPI, "ChannelsTextToSpeechStreamingMessagesConfigureConnectionDataModel"),
    (
        "_common.TtsLanguageCode",
        ASYNCAPI,
        "ChannelsTextToSpeechStreamingMessagesConfigureConnectionDataLanguageCode",
    ),
    (VOICES, ASYNCAPI, "ChannelsTextToSpeechStreamingMessagesConfigureConnectionDataSpeaker"),
    ("stt.SttMode", ASYNCAPI, "speechToTextRealtimeStreaming_mode"),
    ("stt.SttModel", OPENAPI, "Sarvam_Model_API_SpeechToTextBatchModel"),
    ("_chat_models.V2ChatModel", OPENAPI, "V2ModelIds"),
]
MAPPING = [(name, OPENAPI, schema) for name, schema in OPENAPI_SCHEMAS.items()]
MAPPING += [(name, ASYNCAPI, schema) for name, schema in ASYNCAPI_SCHEMAS.items()]
MAPPING += MORE_SCHEMAS
MAPPED_ENUMS = {name for name, _, _ in MAPPING}


# ---- Loading ----------------------------------------------------------------


def spec_dir() -> Path:
    return Path(os.environ.get("SARVAM_SPEC_DIR") or VENDORED)


@functools.cache
def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        pytest.fail(f"{path} does not exist. Create the specs with scripts/update_upstream_specs.py")
    return json.loads(path.read_text(encoding="utf-8"))


def known_drift() -> dict[str, Any]:
    """Always ours, whichever specs are being checked."""
    return load_json(VENDORED / "known-drift.json")


def spec_values(spec: dict[str, Any], file: str, schema: str) -> set[str]:
    values = spec.get("components", {}).get("schemas", {}).get(schema, {}).get("enum")
    if not values:
        pytest.fail(
            f"schema {schema} is not in {file}, or has no enum: renamed or removed? "
            "Update the mapping in tests/test_upstream_specs.py"
        )
    return {str(value) for value in values}


# ---- Our side ---------------------------------------------------------------


def literal_names(source: str) -> list[str]:
    """Names assigned at module level to a ``Literal[...]``, also when it is wrapped in another type."""
    # ``Literal`` itself, and X for ``from typing import Literal as X`` or ``X = Literal``.
    spellings = {"Literal"}
    names: list[str] = []
    for node in _module_level_nodes(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            spellings |= {alias.asname for alias in node.names if alias.name == "Literal" and alias.asname}
        for name, value in _assignments(node):
            if _is_spelling(value, spellings):
                spellings.add(name)
            elif any(_is_literal(child, spellings) for child in ast.walk(value)):
                names.append(name)
    return names


def _assignments(node: ast.AST) -> Iterator[tuple[str, ast.expr]]:
    """Each name that this statement or ``:=`` assigns, with its value."""
    if isinstance(node, ast.Assign):
        for target in node.targets:
            yield from _unpack(target, node.value)
    elif isinstance(node, ast.AnnAssign | ast.NamedExpr) and node.value is not None:
        yield from _unpack(node.target, node.value)


def _unpack(target: ast.expr, value: ast.expr) -> Iterator[tuple[str, ast.expr]]:
    if isinstance(target, ast.Name):
        yield target.id, value
    elif isinstance(target, ast.Starred):
        yield from _unpack(target.value, value)
    elif isinstance(target, ast.Tuple | ast.List):
        values = value.elts if isinstance(value, ast.Tuple | ast.List) else []
        starred = any(isinstance(item, ast.Starred) for item in [*target.elts, *values])
        if starred or len(values) != len(target.elts):
            # No clear pairs: give every name the whole value, so that no Literal is missed.
            values = [value] * len(target.elts)
        for item, item_value in zip(target.elts, values, strict=True):
            yield from _unpack(item, item_value)


def _module_level_nodes(node: ast.AST) -> Iterator[ast.AST]:
    """Everything that runs in module scope: also inside if, try and with, not in functions or classes."""
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            yield child
            yield from _module_level_nodes(child)


def _is_literal(node: ast.AST, spellings: set[str]) -> bool:
    return isinstance(node, ast.Subscript) and _is_spelling(node.value, spellings)


def _is_spelling(node: ast.AST, spellings: set[str]) -> bool:
    # Name.id for ``Literal`` or its alias, Attribute.attr for ``typing.Literal``.
    return getattr(node, "id", None) in spellings or getattr(node, "attr", None) == "Literal"


def discover_literals(folder: Path) -> set[str]:
    found: set[str] = set()
    for path in folder.rglob("*.py"):
        module = ".".join(path.relative_to(folder).with_suffix("").parts)
        found |= {f"{module}.{name}" for name in literal_names(path.read_text(encoding="utf-8"))}
    return found


def literal_values(annotation: Any) -> set[str]:
    """Values as strings, because the spec writes sample rates as strings."""
    if get_origin(annotation) is Literal:
        return {str(value) for value in get_args(annotation)}
    return {value for arg in get_args(annotation) for value in literal_values(arg)}


def our_values(name: str) -> set[str]:
    if name == VOICES:
        return {voice for voices in _data.SPEAKERS_BY_MODEL.values() for voice in voices}
    module, _, attribute = name.rpartition(".")
    return literal_values(getattr(importlib.import_module(f"sarvam_mcp.tools.{module}"), attribute))


# ---- Checks: each returns a list of problems --------------------------------


def compare(
    name: str, schema: str, ours: set[str], spec: set[str], differences: list[dict[str, Any]]
) -> list[str]:
    problems: list[str] = []
    # An entry without ``schema`` applies to every schema of its enum.
    entries = [e for e in differences if e["enum"] == name and e.get("schema", schema) == schema]
    for key, actual, where in (
        ("only_in_spec", spec - ours, "in the spec but not in our code"),
        ("only_in_code", ours - spec, "in our code but not in the spec"),
    ):
        known = {value for entry in entries for value in entry.get(key, [])}
        if new := sorted(actual - known):
            problems.append(f"{name} (schema {schema}): {where}: {new}")
        if gone := sorted(known - actual):
            problems.append(
                f"{name} (schema {schema}): known difference no longer exists: {gone}. "
                f"Delete it from {key} in upstream/known-drift.json"
            )
    return problems


def enum_problems(name: str, file: str, schema: str) -> list[str]:
    spec = spec_values(load_json(spec_dir() / file), file, schema)
    return compare(name, schema, our_values(name), spec, known_drift()["differences"])


def coverage_problems(found: set[str], compared: set[str], not_in_spec: set[str]) -> list[str]:
    problems = [
        f"{name} is not checked: add it to the mapping in tests/test_upstream_specs.py, "
        "or to not_in_spec in upstream/known-drift.json with a reason"
        for name in sorted(found - compared - not_in_spec)
    ]
    problems += [
        f"{name} is both in the mapping and in not_in_spec: remove one"
        for name in sorted(compared & not_in_spec)
    ]
    problems += [
        f"{name} is in the mapping or in not_in_spec, but tools/ has no such Literal: remove it"
        for name in sorted((compared | not_in_spec) - found)
    ]
    return problems


def drift_file_problems(drift: dict[str, Any], known_enums: Iterable[str]) -> list[str]:
    problems: list[str] = []
    for entry in drift["differences"]:
        name = entry.get("enum")
        if name not in known_enums:
            problems.append(f"differences: {name} is not an enum in the mapping")
        if not entry.get("reason", "").strip():
            problems.append(f"differences: {name} has no reason")
        if not entry.get("only_in_spec") and not entry.get("only_in_code"):
            problems.append(f"differences: {name} lists no values")
    for name, reason in drift["not_in_spec"].items():
        if not reason.strip():
            problems.append(f"not_in_spec: {name} has no reason")
    return problems


def checksum_problems(folder: Path) -> list[str]:
    sources = load_json(folder / "SOURCES.json")
    problems: list[str] = []
    for file in (OPENAPI, ASYNCAPI):
        actual = hashlib.sha256((folder / file).read_bytes()).hexdigest()
        expected = sources.get(file, {}).get("sha256")
        if actual != expected:
            problems.append(
                f"{file} has sha256 {actual}, but SOURCES.json says {expected}. "
                "Do not edit it by hand: run scripts/update_upstream_specs.py"
            )
    return problems


def channel_problems(paths: dict[str, str], spec: dict[str, Any]) -> list[str]:
    channels = sorted(spec.get("channels", {}))
    return [
        f"{name} = {path!r} is not a channel in {ASYNCAPI}. Channels: {channels}"
        for name, path in paths.items()
        if path not in channels
    ]


# ---- The real code against the specs ----------------------------------------


@pytest.mark.parametrize(("name", "file", "schema"), MAPPING)
def test_enum_matches_spec(name: str, file: str, schema: str):
    problems = enum_problems(name, file, schema)
    assert not problems, "\n".join(problems)


def test_every_literal_in_tools_is_accounted_for():
    problems = coverage_problems(
        discover_literals(TOOLS_DIR), MAPPED_ENUMS - {VOICES}, set(known_drift()["not_in_spec"])
    )
    assert not problems, "\n".join(problems)


def test_known_drift_file_is_well_formed():
    problems = drift_file_problems(known_drift(), MAPPED_ENUMS)
    assert not problems, "\n".join(problems)


def test_vendored_specs_match_their_checksums():
    problems = checksum_problems(VENDORED)
    assert not problems, "\n".join(problems)


def test_websocket_paths_are_channels_in_the_spec():
    paths = {"stt.STT_REALTIME_PATH": stt.STT_REALTIME_PATH, "tts.TTS_STREAM_PATH": tts.TTS_STREAM_PATH}
    problems = channel_problems(paths, load_json(spec_dir() / ASYNCAPI))
    assert not problems, "\n".join(problems)


# ---- The checks themselves, on made-up data ---------------------------------


def test_compare_reports_new_values_on_either_side():
    problems = compare("x.Color", "ColorIds", {"red", "blue"}, {"red", "green"}, [])
    assert problems == [
        "x.Color (schema ColorIds): in the spec but not in our code: ['green']",
        "x.Color (schema ColorIds): in our code but not in the spec: ['blue']",
    ]


def test_compare_accepts_known_differences_of_that_enum_only():
    entry = {"only_in_spec": ["green"], "only_in_code": ["blue"], "reason": "known"}
    ours, spec = {"red", "blue"}, {"red", "green"}
    assert compare("x.Color", "ColorIds", ours, spec, [{"enum": "x.Color", **entry}]) == []
    assert len(compare("x.Color", "ColorIds", ours, spec, [{"enum": "x.Other", **entry}])) == 2


def test_known_difference_can_be_limited_to_one_schema():
    entry = {"enum": "x.Color", "schema": "ColorIds", "only_in_spec": ["green"], "reason": "known"}
    assert compare("x.Color", "ColorIds", {"red"}, {"red", "green"}, [entry]) == []
    assert compare("x.Color", "OtherIds", {"red"}, {"red"}, [entry]) == []
    assert compare("x.Color", "OtherIds", {"red"}, {"red", "green"}, [entry]) == [
        "x.Color (schema OtherIds): in the spec but not in our code: ['green']"
    ]


def test_value_removed_from_only_the_websocket_enum_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    schema = "ChannelsTextToSpeechStreamingMessagesConfigureConnectionDataModel"
    shutil.copyfile(VENDORED / OPENAPI, tmp_path / OPENAPI)
    # Not load_json: its result is cached and shared, so it must not be changed.
    spec = json.loads((VENDORED / ASYNCAPI).read_text(encoding="utf-8"))
    spec["components"]["schemas"][schema]["enum"].remove("bulbul:v3")
    (tmp_path / ASYNCAPI).write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.setenv("SARVAM_SPEC_DIR", str(tmp_path))
    problems = [p for entry in MAPPING if entry[0] == "_common.TtsModel" for p in enum_problems(*entry)]
    assert problems == [f"_common.TtsModel (schema {schema}): in our code but not in the spec: ['bulbul:v3']"]


@pytest.mark.parametrize("key", ["only_in_spec", "only_in_code"])
def test_compare_reports_a_known_difference_that_is_gone(key: str):
    differences = [{"enum": "x.Color", key: ["green"], "reason": "known"}]
    problems = compare("x.Color", "ColorIds", {"red", "green"}, {"red", "green"}, differences)
    assert len(problems) == 1
    assert "x.Color" in problems[0] and "['green']" in problems[0] and key in problems[0]


def test_literal_values_are_strings_and_unwrapped():
    assert literal_values(Literal[8000, 16000]) == {"8000", "16000"}
    assert literal_values(Literal["a", "b"] | None) == {"a", "b"}
    assert literal_values(Annotated[list[Literal["a"]], "note"]) == {"a"}


@pytest.mark.parametrize("schemas", [{}, {"ColorIds": {"type": "string"}}, {"ColorIds": {"enum": []}}])
def test_missing_schema_or_enum_fails(schemas: dict[str, Any]):
    with pytest.raises(pytest.fail.Exception, match="schema ColorIds is not in openapi.json"):
        spec_values({"components": {"schemas": schemas}}, OPENAPI, "ColorIds")


def test_new_literals_are_discovered(tmp_path: Path):
    source = """
import typing
from typing import Annotated, Literal, TypeAlias
from other import Imported as Alias

Plain = Literal["a"]
Annotation: TypeAlias = Literal["a"]
Optional = Literal["a"] | None
Wrapped = Annotated[list[typing.Literal["a"]], "note"]
Reused = Alias
NUMBER = 1

def function(argument: Literal["a"] = "a"):
    Local = Literal["a"]
"""
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "new.py").write_text(source, encoding="utf-8")
    expected = {"sub.new.Plain", "sub.new.Annotation", "sub.new.Optional", "sub.new.Wrapped"}
    assert discover_literals(tmp_path) == expected


@pytest.mark.parametrize("module", ["typing", "typing_extensions"])
def test_literal_imported_under_another_name_is_discovered(module: str):
    assert literal_names(f"from {module} import Literal as L\nMode = L[1]\nOther = list[int]") == ["Mode"]


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("Mode, Format = Literal[1], Literal[2]", ["Mode", "Format"]),
        ("Mode, NUMBER = Literal[1], 2", ["Mode"]),
        ("[Mode, (NUMBER, Format)] = [Literal[1], (2, Literal[3])]", ["Mode", "Format"]),
        ("Mode, *Rest = Literal[1], Literal[2], Literal[3]", ["Mode", "Rest"]),
        ("Mode = Format = Literal[1]", ["Mode", "Format"]),
        ("(Mode := Literal[1])", ["Mode"]),
        ("L = Literal\nMode = L[1]", ["Mode"]),
        ("L = typing.Literal\nMode = L[1]", ["Mode"]),
        ("L: Any = Literal\nM = L\nMode = M[1]", ["Mode"]),
        ("L, NUMBER = Literal, 2\nMode = L[1]", ["Mode"]),
    ],
)
def test_every_form_of_assignment_is_discovered(statement: str, expected: list[str]):
    assert literal_names(statement) == expected


def test_literals_in_module_level_blocks_are_discovered():
    source = """
from typing import Literal

if True:
    InIf = Literal[1]
else:
    InElse = Literal[1]
try:
    InTry = Literal[1]
except ImportError:
    with context:
        InNested = Literal[1]

if True:
    def function():
        Local = Literal[1]

    class Class:
        Attribute = Literal[1]
"""
    assert literal_names(source) == ["InIf", "InElse", "InTry", "InNested"]


def test_coverage_reports_unlisted_leftover_and_double_entries():
    assert coverage_problems({"x.A", "x.B"}, {"x.A"}, {"x.B"}) == []
    for found, compared, not_in_spec, message in (
        ({"x.A"}, set(), set(), "x.A is not checked"),
        ({"x.A"}, {"x.A"}, {"x.A"}, "x.A is both"),
        (set(), {"x.A"}, set(), "tools/ has no such Literal"),
        (set(), set(), {"x.A"}, "tools/ has no such Literal"),
    ):
        problems = coverage_problems(found, compared, not_in_spec)
        assert len(problems) == 1 and "x.A" in problems[0] and message in problems[0]


def test_malformed_drift_entries_are_reported():
    drift = {
        "differences": [
            {"enum": "x.A", "only_in_spec": ["a"], "reason": " "},
            {"enum": "x.Unknown", "only_in_spec": ["a"], "reason": "known"},
            {"enum": "x.A", "only_in_code": [], "reason": "known"},
        ],
        "not_in_spec": {"x.B": ""},
    }
    assert drift_file_problems(drift, {"x.A"}) == [
        "differences: x.A has no reason",
        "differences: x.Unknown is not an enum in the mapping",
        "differences: x.A lists no values",
        "not_in_spec: x.B has no reason",
    ]


def test_changed_spec_file_is_reported(tmp_path: Path):
    for file in (OPENAPI, ASYNCAPI, "SOURCES.json"):
        shutil.copyfile(VENDORED / file, tmp_path / file)
    assert checksum_problems(tmp_path) == []
    with (tmp_path / ASYNCAPI).open("ab") as copy:
        copy.write(b" ")
    problems = checksum_problems(tmp_path)
    assert len(problems) == 1 and problems[0].startswith(ASYNCAPI)


def test_unknown_websocket_path_is_reported():
    problems = channel_problems({"x.PATH": "/old/ws"}, {"channels": {"/new/ws": {}}})
    assert len(problems) == 1
    assert "x.PATH" in problems[0] and "/old/ws" in problems[0] and "/new/ws" in problems[0]


def test_spec_folder_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.delenv("SARVAM_SPEC_DIR", raising=False)
    assert spec_dir() == VENDORED
    monkeypatch.setenv("SARVAM_SPEC_DIR", "")
    assert spec_dir() == VENDORED
    monkeypatch.setenv("SARVAM_SPEC_DIR", str(tmp_path))
    assert spec_dir() == tmp_path
    with pytest.raises(pytest.fail.Exception, match="does not exist"):
        load_json(spec_dir() / OPENAPI)
