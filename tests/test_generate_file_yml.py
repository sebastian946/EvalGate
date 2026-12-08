import json
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from evalgate.controller.generate_file_yml import put_tests_in_yaml_file

YAML_PATH = Path("evalgate_files/evalgate.yaml")


def write_goldens(goldens):
    Path("datasets").mkdir(exist_ok=True)
    Path("datasets/goldens.json").write_text(
        json.dumps(goldens, ensure_ascii=False), encoding="utf-8"
    )


def read_yaml():
    return YAML().load(YAML_PATH.read_text(encoding="utf-8"))


GOLDENS = [
    {"input": "¿Cuántos días tengo para devolverlo?", "expected_output": "30 días."},
    {"input": "Is the store open on Sundays?", "expected_output": "No."},
]


def test_creates_the_folder_and_base_configuration(workdir):
    write_goldens(GOLDENS)

    assert put_tests_in_yaml_file() == YAML_PATH

    data = read_yaml()
    assert data["app"]["endpoint"] == "http://localhost:8000"
    assert data["thresholds"] == {"faithfulness": 0.8, "answer_relevance": 0.7}
    assert [dict(test) for test in data["tests"]] == GOLDENS


def test_keeps_accents_in_utf8(workdir):
    write_goldens(GOLDENS)
    put_tests_in_yaml_file()
    assert "¿Cuántos días tengo para devolverlo?" in YAML_PATH.read_text(encoding="utf-8")


def test_running_twice_does_not_duplicate_tests(workdir):
    write_goldens(GOLDENS)
    put_tests_in_yaml_file()
    put_tests_in_yaml_file()
    assert len(read_yaml()["tests"]) == 2


def test_new_goldens_are_added_to_existing_tests(workdir):
    write_goldens(GOLDENS[:1])
    put_tests_in_yaml_file()
    write_goldens(GOLDENS)
    put_tests_in_yaml_file()
    assert [test["input"] for test in read_yaml()["tests"]] == [g["input"] for g in GOLDENS]


def test_keeps_values_the_user_edited(workdir):
    write_goldens(GOLDENS[:1])
    put_tests_in_yaml_file()
    YAML_PATH.write_text(
        YAML_PATH.read_text(encoding="utf-8").replace("0.8", "0.95"), encoding="utf-8"
    )
    write_goldens(GOLDENS)
    put_tests_in_yaml_file()
    assert read_yaml()["thresholds"]["faithfulness"] == 0.95


def test_no_temporary_file_is_left(workdir):
    write_goldens(GOLDENS)
    put_tests_in_yaml_file()
    assert sorted(p.name for p in Path("evalgate_files").iterdir()) == ["evalgate.yaml"]


def test_missing_goldens_file(workdir):
    with pytest.raises(FileNotFoundError):
        put_tests_in_yaml_file()
