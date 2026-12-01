# SPDX-License-Identifier: MPL-2.0
import json
import sys

import pytest

from corinthos.provider_adapters import claude


@pytest.fixture
def native_claude(tmp_path):
    state = tmp_path / "native-state.json"
    audit = tmp_path / "native-audit.json"
    script = tmp_path / "native-claude.py"
    script.write_text(
        "import json,sys,os\n"
        "from pathlib import Path\n"
        f"state=Path({str(state)!r}); audit=Path({str(audit)!r})\n"
        "value=json.loads(state.read_text())\n"
        "args=sys.argv[1:]\n"
        "if args[:2]==['auth','login']:\n"
        " value['account']={'subscriptionType':'pro','tokenSource':'oauth'}\n"
        " value['login_count']=value.get('login_count',0)+1\n"
        " state.write_text(json.dumps(value)); print('{}'); sys.exit(0)\n"
        "if '--input-format' in args:\n"
        " request=json.loads(sys.stdin.readline())\n"
        " audit.write_text(json.dumps({'args':args,'request':request,'cwd':os.getcwd()}))\n"
        " assert request['type']=='control_request'\n"
        " assert request['request']['subtype']=='initialize'\n"
        " response={'models':value.get('models',[{'value':'sonnet','displayName':'Sonnet','description':'Native model','supportedEffortLevels':['low','high']}]),'account':value['account']}\n"
        " print(json.dumps({'type':'control_response','response':{'subtype':'success','request_id':request['request_id'],'response':response}}),flush=True)\n"
        "else:\n"
        " prompt=sys.stdin.read()\n"
        " audit.write_text(json.dumps({'args':args,'prompt':prompt,'cwd':os.getcwd()}))\n"
        " print(json.dumps(value['result']))\n",
        encoding="utf-8",
    )
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "Completed the requested task.",
        "structured_output": {"status": "success", "report": "Changed and tested."},
        "usage": {"input_tokens": 9, "output_tokens": 4},
        "modelUsage": {"claude-sonnet-native": {"inputTokens": 9, "outputTokens": 4}},
    }
    state.write_text(json.dumps({"account": {}, "result": result}), encoding="utf-8")
    return [sys.executable, str(script)], state, audit


@pytest.mark.parametrize(
    "account,authenticated,eligible",
    [
        (
            {"subscriptionType": "pro", "tokenSource": "oauth", "email": "private@example.test"},
            True,
            True,
        ),
        ({"subscriptionType": "future", "tokenSource": "oauth"}, True, None),
        ({"tokenSource": "oauth"}, True, None),
        ({"subscriptionType": "pro", "apiKeySource": "environment"}, True, False),
        ({"subscriptionType": "free", "tokenSource": "oauth"}, True, False),
        (
            {
                "subscriptionType": "pro",
                "tokenSource": "none",
                "apiKeySource": "none",
                "email": "stale@example.test",
            },
            False,
            None,
        ),
        ({"tokenSource": "none", "apiKeySource": "none"}, False, None),
        ({}, False, None),
    ],
)
def test_native_initialization_reads_metadata_without_a_model_turn(
    native_claude, tmp_path, account, authenticated, eligible
):
    command, state, audit = native_claude
    value = json.loads(state.read_text())
    value["account"] = account
    state.write_text(json.dumps(value))
    result = claude.probe(command, tmp_path)
    assert result["authenticated"] is authenticated
    assert result["eligible"] is eligible
    assert result["plan"] == account.get("subscriptionType")
    assert result["account_id"] is None
    assert "private@example.test" not in json.dumps(result)
    assert result["usage"] == []
    assert result["ordinary_usage_allowed"] is None
    assert result["models"][0]["id"] == "sonnet"
    assert result["models"][0]["reasoning_efforts"] == ["low", "high"]
    request = json.loads(audit.read_text())
    assert request["request"]["request"] == {"subtype": "initialize", "hooks": None}
    assert "--bare" not in request["args"]
    assert json.loads(state.read_text()).get("login_count", 0) == 0


def test_explicit_login_uses_native_auth_flow_then_rechecks(native_claude, tmp_path):
    command, state, _ = native_claude
    result = claude.probe(command, tmp_path, login=True)
    assert result["authenticated"] and result["eligible"]
    assert json.loads(state.read_text())["login_count"] == 1


def test_malformed_native_auth_source_is_rejected(native_claude, tmp_path):
    command, state, _ = native_claude
    value = json.loads(state.read_text())
    value["account"] = {"subscriptionType": "pro", "tokenSource": True}
    state.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="authentication source"):
        claude.probe(command, tmp_path)


@pytest.mark.parametrize("models", [None, [{}], [None]])
def test_claude_catalog_failure_preserves_verified_paid_account(native_claude, tmp_path, models):
    command, state, _ = native_claude
    value = json.loads(state.read_text())
    value.update(account={"subscriptionType": "pro", "tokenSource": "oauth"}, models=models)
    state.write_text(json.dumps(value))
    result = claude.probe(command, tmp_path)
    assert result["authenticated"] and result["eligible"]
    assert result["plan"] == "pro"
    assert result["models"] == []


def test_unconfirmed_connection_cleanup_does_not_start_another_login(monkeypatch, tmp_path):
    def unconfirmed(*args):
        raise RuntimeError("Native provider descendants could not be confirmed stopped.")

    def another_process(*args, **kwargs):
        pytest.fail("Login started after unconfirmed native cleanup")

    monkeypatch.setattr(claude, "_initialize", unconfirmed)
    monkeypatch.setattr(claude, "run_native", another_process)
    with pytest.raises(RuntimeError, match="confirmed stopped"):
        claude.probe("unused-claude.exe", tmp_path, login=True)


def test_native_turn_passes_long_stdin_model_effort_and_schema(native_claude, tmp_path):
    command, _, audit = native_claude
    schema = {"type": "object", "required": ["status", "report"]}
    result = claude.complete(
        command, "a" * 100000, tmp_path, "sonnet", reasoning_effort="high", schema=schema
    )
    request = json.loads(audit.read_text())
    assert request["prompt"] == "a" * 100000
    assert len(" ".join(request["args"])) < 1000
    assert request["args"][request["args"].index("--model") + 1] == "sonnet"
    assert request["args"][request["args"].index("--effort") + 1] == "high"
    assert json.loads(request["args"][request["args"].index("--json-schema") + 1]) == schema
    assert result == {
        "text": "Completed the requested task.",
        "structured_output": {"status": "success", "report": "Changed and tested."},
        "usage": {"input_tokens": 9, "output_tokens": 4},
        "model": "claude-sonnet-native",
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"is_error": True},
        {"subtype": "error_max_structured_output_retries"},
        {"structured_output": None},
        {"structured_output": []},
    ],
)
def test_failed_or_missing_native_structured_output_is_not_success(
    native_claude, tmp_path, changes
):
    command, state, _ = native_claude
    value = json.loads(state.read_text())
    value["result"].update(changes)
    state.write_text(json.dumps(value))
    with pytest.raises((ValueError, RuntimeError)):
        claude.complete(command, "task", tmp_path, "sonnet", schema={"type": "object"})
