# SPDX-License-Identifier: MPL-2.0
import json
import sys

import pytest

from corinthos.provider_adapters import codex


@pytest.fixture
def native(tmp_path, monkeypatch):
    script = tmp_path / "codex_fixture.py"
    script.write_text(
        r"""
import json,os,sys
from pathlib import Path
def emit(value):
    print(json.dumps(value),flush=True)
if 'app-server' in sys.argv:
    account=json.loads(os.environ.get('CORINTHOS_FIXTURE_ACCOUNT','{"type":"chatgpt","planType":"plus","email":"not-an-account-id@example.test"}'))
    read_count=0
    for line in sys.stdin:
        r=json.loads(line)
        assert 'jsonrpc' not in r
        method=r['method']
        if method=='initialized':
            continue
        if method=='initialize':
            assert r['params']['clientInfo']['name']=='corinthos'
            value={'userAgent':'codex-fixture/0.167.0'}
        elif method=='account/read':
            assert r['params']=={'refreshToken':True}
            read_count+=1
            if read_count>1 and os.environ.get('CORINTHOS_FIXTURE_ACCOUNT_SWITCH'):
                account={'type':'chatgpt','planType':'plus','email':'different-account@example.test'}
            value={'account':account,'requiresOpenaiAuth':True}
        elif method=='account/login/start':
            assert r['params']=={'type':'chatgpt'}
            account={'type':'chatgpt','planType':'pro'}
            emit({'method':'account/login/completed','params':{'loginId':'owned-login','success':True}})
            value={'type':'chatgpt','loginId':'owned-login','authUrl':'https://auth.openai.com/authorize?state=fixture'}
        elif method=='model/list':
            assert r['params']['includeHidden'] is False
            catalog_mode=os.environ.get('CORINTHOS_FIXTURE_CATALOG_FAILURE')
            if catalog_mode:
                emit({'id':r['id'],'error':{'code':-32601,'message':'catalog unavailable'}} if catalog_mode=='unavailable' else {'id':r['id'],'result':{'data':None}})
                continue
            if not r['params'].get('cursor'):
                value={'data':[{'id':'picker-large','model':'coding-large','displayName':'Coding large','supportedReasoningEfforts':[{'reasoningEffort':'low'},{'reasoningEffort':'high'}],'defaultReasoningEffort':'high','isDefault':True,'hidden':False}],'nextCursor':'second-page'}
            else:
                assert r['params']['cursor']=='second-page'
                value={'data':[{'id':'picker-small','model':'coding-small','displayName':'Coding small','supportedReasoningEfforts':[{'reasoningEffort':'low'}],'defaultReasoningEffort':'low','isDefault':False,'hidden':False}],'nextCursor':None}
        elif method=='account/rateLimits/read':
            if os.environ.get('CORINTHOS_FIXTURE_QUOTA_UNAVAILABLE'):
                emit({'id':r['id'],'error':{'code':-32601,'message':'unsupported'}})
                continue
            value={'accountId':'opaque-fixture-id','ordinaryUsageAllowed':None,'rateLimits':{'primary':{'usedPercent':25,'windowDurationMins':300,'resetsAt':12345},'secondary':{'usedPercent':60,'windowDurationMins':10080,'resetsAt':None}}}
            if os.environ.get('CORINTHOS_FIXTURE_MALFORMED_QUOTA'):
                value['ordinaryUsageAllowed']=False
                value['rateLimits']['primary']['usedPercent']=101
        else:
            raise AssertionError('Unexpected inference/auth request: '+method)
        emit({'id':r['id'],'result':value})
else:
    assert 'exec' in sys.argv and '--json' in sys.argv and sys.argv[-1]=='-'
    assert sys.argv[sys.argv.index('--model')+1]=='coding-large'
    assert '--sandbox' not in sys.argv and '--ask-for-approval' not in sys.argv
    assert '--ephemeral' in sys.argv and '--skip-git-repo-check' in sys.argv
    prompt=sys.stdin.read()
    assert len(prompt)>40000 and prompt not in sys.argv
    assert 'model_reasoning_effort="high"' in sys.argv
    schema=json.loads(Path(sys.argv[sys.argv.index('--output-schema')+1]).read_text())
    assert schema['type']=='object'
    emit({'type':'thread.started','thread_id':'fixture'})
    emit({'type':'item.completed','item':{'type':'agent_message','text':json.dumps({'status':'success','report':'Actual selected model completed the task.'})}})
    if os.environ.get('CORINTHOS_FIXTURE_TURN_FAILED'):
        emit({'type':'turn.failed','error':{'message':'fixture failure'}})
    else:
        emit({'type':'turn.completed','usage':{'input_tokens':42,'output_tokens':7}})
""",
        encoding="utf-8",
    )
    return [sys.executable, str(script)]


def test_codex_probe_uses_native_account_catalog_and_separate_quota(native, tmp_path):
    result = codex.probe(native, tmp_path)
    assert result["authenticated"] is True
    assert result["eligible"] is True
    assert result["plan"] == "plus"
    assert result["account_id"] == "opaque-fixture-id"
    assert [model["id"] for model in result["models"]] == ["coding-large", "coding-small"]
    assert result["models"][0]["reasoning_efforts"] == ["low", "high"]
    assert result["usage"][0]["used_percent"] == 25
    assert result["usage"][1]["resets_at"] is None
    assert result["ordinary_usage_allowed"] is None
    assert "example.test" not in json.dumps(result)


@pytest.mark.parametrize(
    "account,authenticated,eligible",
    [
        (None, False, None),
        ({"type": "apiKey"}, True, False),
        ({"type": "futureAuth"}, True, None),
        ({"type": "chatgpt", "planType": "free"}, True, False),
        ({"type": "chatgpt", "planType": "future-plan"}, True, None),
        ({"type": "chatgpt", "planType": "business"}, True, True),
        ({"type": "chatgpt", "planType": "enterprise_cbp_automation"}, True, True),
    ],
)
def test_codex_paid_proof_is_explicit(
    native, tmp_path, monkeypatch, account, authenticated, eligible
):
    monkeypatch.setenv("CORINTHOS_FIXTURE_ACCOUNT", json.dumps(account))
    result = codex.probe(native, tmp_path)
    assert result["authenticated"] is authenticated
    assert result["eligible"] is eligible


def test_codex_login_is_opt_in_and_keeps_native_credentials(native, tmp_path, monkeypatch):
    monkeypatch.setenv("CORINTHOS_FIXTURE_ACCOUNT", "null")
    opened = []
    assert codex.probe(native, tmp_path)["authenticated"] is False
    connected = codex.probe(native, tmp_path, login=True, on_login=opened.append)
    assert connected["plan"] == "pro"
    assert opened == ["https://auth.openai.com/authorize?state=fixture"]


def test_codex_missing_quota_stays_unavailable(native, tmp_path, monkeypatch):
    monkeypatch.setenv("CORINTHOS_FIXTURE_QUOTA_UNAVAILABLE", "1")
    result = codex.probe(native, tmp_path)
    assert result["eligible"] is True
    assert result["usage"] == []
    assert result["ordinary_usage_allowed"] is None


@pytest.mark.parametrize("mode", ["unavailable", "malformed"])
def test_codex_catalog_failure_preserves_verified_paid_account(native, tmp_path, monkeypatch, mode):
    monkeypatch.setenv("CORINTHOS_FIXTURE_CATALOG_FAILURE", mode)
    result = codex.probe(native, tmp_path)
    assert result["authenticated"] and result["eligible"]
    assert result["plan"] == "plus"
    assert result["models"] == []
    assert result["usage"]


def test_codex_invalid_percentage_cannot_clear_explicit_usage_denial(native, tmp_path, monkeypatch):
    monkeypatch.setenv("CORINTHOS_FIXTURE_MALFORMED_QUOTA", "1")
    result = codex.probe(native, tmp_path)
    assert result["eligible"] is True
    assert result["usage"] == []
    assert result["ordinary_usage_allowed"] is False


def test_codex_account_change_during_probe_does_not_publish_mixed_observations(
    native, tmp_path, monkeypatch
):
    monkeypatch.setenv("CORINTHOS_FIXTURE_ACCOUNT_SWITCH", "1")
    with pytest.raises(RuntimeError, match="account changed"):
        codex.probe(native, tmp_path)


def test_codex_complete_sends_long_prompt_model_effort_and_schema(native, tmp_path):
    result = codex.complete(
        native,
        "Task context. " * 4000,
        tmp_path,
        "coding-large",
        reasoning_effort="high",
        schema={"type": "object"},
    )
    assert result["structured_output"] == {
        "status": "success",
        "report": "Actual selected model completed the task.",
    }
    assert result["usage"] == {"input_tokens": 42, "output_tokens": 7}
    assert result["model"] is None


def test_codex_failed_turn_never_becomes_a_success(native, tmp_path, monkeypatch):
    monkeypatch.setenv("CORINTHOS_FIXTURE_TURN_FAILED", "1")
    with pytest.raises(RuntimeError, match="failed"):
        codex.complete(
            native,
            "Task context. " * 4000,
            tmp_path,
            "coding-large",
            reasoning_effort="high",
            schema={"type": "object"},
        )


def test_codex_preserves_explicit_native_policy_refusal_without_retry(tmp_path, monkeypatch):
    calls = []

    def cancelled():
        return False

    def refused(command, prompt, cwd, **kwargs):
        calls.append((command, prompt, cwd, kwargs))
        raise RuntimeError("Native policy refused execution")

    monkeypatch.setattr(codex, "run_native", refused)
    executable = ["codex", "--ask-for-approval", "untrusted", "--sandbox", "read-only"]
    with pytest.raises(RuntimeError, match="policy refused"):
        codex.complete(
            executable, "Task", tmp_path, "coding-large", cancelled=cancelled, owner_fd=9, timeout=7
        )
    assert len(calls) == 1
    command, prompt, cwd, kwargs = calls[0]
    assert command[: len(executable)] == executable
    assert command.count("--ask-for-approval") == command.count("--sandbox") == 1
    assert "never" not in command and "workspace-write" not in command
    assert prompt == "Task" and cwd == tmp_path
    assert kwargs == {"cancelled": cancelled, "owner_fd": 9, "timeout": 7}
