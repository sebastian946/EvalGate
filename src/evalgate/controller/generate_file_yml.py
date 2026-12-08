import json
from pathlib import Path

from ruamel.yaml import YAML

path = Path("./evalgate_files/evalgate.yaml")
json_file = Path("./datasets/goldens.json")

yaml = YAML()
yaml.indent(mapping=2, sequence=4, offset=2)
yaml.preserve_quotes = True


def create_yaml_file():
    path.parent.mkdir(parents=True, exist_ok=True)
    base_configuration = {
        "app": {
            "endpoint": "http://localhost:8000",
        },
        "thresholds": {
            "faithfulness": 0.8,
            "answer_relevance": 0.7,
        },
        "tests": []
    }

    with path.open("w", encoding="utf-8") as f:
        yaml.dump(base_configuration, f)


def put_tests_in_yaml_file() -> Path:
    if not path.exists():
        create_yaml_file()

    if not json_file.exists():
        raise FileNotFoundError(f"JSON file not found: {json_file}")

    with json_file.open("r", encoding="utf-8") as f:
        goldens_data = json.load(f)

    with path.open("r", encoding="utf-8") as f:
        yaml_data = yaml.load(f) or {}

    tests = yaml_data.get("tests") or []
    yaml_data["tests"] = tests

    # Skip tests whose input is already in the file, so running twice doesn't duplicate them
    existing_inputs = {test.get("input") for test in tests}

    for golden in goldens_data:
        if golden.get("input") in existing_inputs:
            continue
        tests.append({
            "input": golden.get("input"),
            "expected_output": golden.get("expected_output"),
        })
        existing_inputs.add(golden.get("input"))

    # Write to a temp file first, then replace, so a failed write doesn't corrupt the YAML
    temp_path = path.with_suffix(".tmp.yaml")
    with temp_path.open("w", encoding="utf-8") as f:
        yaml.dump(yaml_data, f)

    temp_path.replace(path)
    return path
