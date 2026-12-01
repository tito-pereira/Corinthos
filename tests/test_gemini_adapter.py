# SPDX-License-Identifier: MPL-2.0
import json
import sys
from concurrent.futures import CancelledError

import pytest

from corinthos.provider_adapters import gemini

_SERVER = r"""
import json,sys
from pathlib import Path
config = CONFIG
log = Path(LOG)
authenticated = not config.get('requires_auth', False)
selected = 'available-flash'
def emit(value):
 print(json.dumps(value), flush=True)
def update(value):
 emit({'jsonrpc':'2.0','method':'session/update','params':{'sessionId':'s1','update':value}})
for line in sys.stdin:
 request = json.loads(line)
 with log.open('a') as stream: stream.write(json.dumps(request)+'\n')
 method,params = request['method'],request.get('params',{})
 if method == 'initialize':
  assert params['clientCapabilities']['terminal'] is False
  assert params['clientCapabilities']['fs']['readTextFile'] is False
  result = {'protocolVersion':1,'authMethods':[{'id':'oauth-personal','name':'Google'}]}
 elif method == 'authenticate':
  assert params['methodId'] == 'oauth-personal'
  authenticated = True
  result = {}
 elif method == 'session/new':
  if not authenticated:
   emit({'jsonrpc':'2.0','id':request['id'],'error':{'code':-32000,'message':'Authentication required'}})
   continue
  assert Path(params['cwd']).is_absolute() and params['mcpServers'] == []
  update({'sessionUpdate':'available_commands_update','availableCommands':[{'name':'about'}] if config.get('about',True) else []})
  result = {'sessionId':'s1','models':{'currentModelId':'available-flash','availableModels':[{'modelId':'available-pro','name':'Available Pro'},{'modelId':'available-flash','name':'Available Flash'}]},'modes':{'currentModeId':'default','availableModes':[{'id':'default'},{'id':'yolo'}]}}
  if 'models' in config: result['models'] = config['models']
 elif method == 'session/set_model':
  selected = params['modelId']; result = {}
 elif method == 'session/set_mode':
  assert params['modeId'] == 'yolo'; result = {}
 elif method == 'session/prompt':
  text = params['prompt'][0]['text']
  if text == '/about':
   assert config.get('about',True)
   update({'sessionUpdate':'agent_message_chunk','content':{'type':'text','text':'Gemini CLI Info:\n- Auth Type: '+config.get('auth_type','oauth-personal')+'\n- User Email: never-retain@example.invalid\n- Tier: '+config.get('tier','Google AI Pro')}})
   update({'sessionUpdate':'usage_update','used':200,'size':1000})
   result = {'stopReason':'end_turn','usage':{'inputTokens':0,'outputTokens':0,'totalTokens':config.get('about_tokens',0)}}
  else:
   assert selected == 'available-pro' and len(text)>100000
   update({'sessionUpdate':'agent_message_chunk','content':{'type':'text','text':config.get('reply','{"status":"success","report":"Native task completed"}')}})
   result = {'stopReason':config.get('stop_reason','end_turn'),'usage':{'inputTokens':12,'outputTokens':8,'totalTokens':20},'_meta':{'quota':{'model_usage':[{'model':'reported-gemini','token_count':{'input_tokens':12,'output_tokens':8}}]}}}
 else:
  raise AssertionError(method)
 emit({'jsonrpc':'2.0','id':request['id'],'result':result})
 if method == 'session/set_mode' and config.get('late_mode_notice'):
  update({'sessionUpdate':'agent_message_chunk','content':{'type':'text','text':'[MODE_UPDATE] yolo'}})
"""


def native(tmp_path, **config):
    script = tmp_path / "gemini.py"
    log = tmp_path / "wire.jsonl"
    script.write_text(_SERVER.replace("CONFIG", repr(config)).replace("LOG", repr(str(log))))
    return [sys.executable, str(script)], log


def frames(log):
    return [json.loads(line) for line in log.read_text().splitlines()]


def test_native_gemini_probe_uses_advertised_zero_token_account_command(tmp_path):
    command, log = native(tmp_path)
    value = gemini.probe(command, tmp_path, timeout=5)
    assert value["authenticated"] and value["eligible"]
    assert value["plan"] == "Google AI Pro"
    assert [item["id"] for item in value["models"]] == ["available-pro", "available-flash"]
    assert value["usage"] == [] and value["ordinary_usage_allowed"] is None
    assert "never-retain" not in json.dumps(value)
    prompts = [
        frame["params"]["prompt"] for frame in frames(log) if frame["method"] == "session/prompt"
    ]
    assert prompts == [[{"type": "text", "text": "/about"}]]


@pytest.mark.parametrize("models", [None, {"availableModels": None}, {"availableModels": [None]}])
def test_gemini_catalog_failure_preserves_zero_token_paid_account_proof(tmp_path, models):
    command, log = native(tmp_path, models=models)
    value = gemini.probe(command, tmp_path, timeout=5)
    assert value["authenticated"] and value["eligible"]
    assert value["plan"] == "Google AI Pro"
    assert value["models"] == []
    assert [
        frame["params"]["prompt"] for frame in frames(log) if frame["method"] == "session/prompt"
    ] == [[{"type": "text", "text": "/about"}]]


@pytest.mark.parametrize(
    "config,eligible",
    [
        ({"about": False}, None),
        ({"tier": "New future plan"}, None),
        ({"tier": "Free"}, False),
        ({"auth_type": "gemini-api-key"}, False),
    ],
)
def test_gemini_does_not_infer_paid_access_or_probe_with_unadvertised_prompt(
    tmp_path, config, eligible
):
    command, log = native(tmp_path, **config)
    value = gemini.probe(command, tmp_path, timeout=5)
    assert value["eligible"] is eligible
    if config.get("about") is False:
        assert all(frame["method"] != "session/prompt" for frame in frames(log))


def test_gemini_login_is_native_and_requires_explicit_connection_action(tmp_path):
    command, log = native(tmp_path, requires_auth=True)
    assert gemini.probe(command, tmp_path, timeout=5)["authenticated"] is False
    assert all(frame["method"] != "authenticate" for frame in frames(log))
    log.unlink()
    assert gemini.probe(command, tmp_path, login=True, timeout=5)["eligible"] is True
    assert [frame["params"] for frame in frames(log) if frame["method"] == "authenticate"] == [
        {"methodId": "oauth-personal"}
    ]


@pytest.mark.parametrize("tokens", [1, False])
def test_gemini_account_metadata_requires_explicit_zero_token_native_completion(tmp_path, tokens):
    command, _ = native(tmp_path, about_tokens=tokens)
    with pytest.raises(ValueError, match="zero-token"):
        gemini.probe(command, tmp_path, timeout=5)


@pytest.mark.parametrize("late_mode_notice", [False, True])
def test_gemini_long_task_selects_model_and_returns_structured_native_result(
    tmp_path, late_mode_notice
):
    command, log = native(tmp_path, late_mode_notice=late_mode_notice)
    result = gemini.complete(
        command, "a" * 100001, tmp_path, "available-pro", schema={"type": "object"}, timeout=5
    )
    assert result["structured_output"] == {"status": "success", "report": "Native task completed"}
    assert result["usage"]["total_tokens"] == 20
    assert result["model"] == "reported-gemini"
    assert [
        frame["params"]["modelId"]
        for frame in frames(log)
        if frame["method"] == "session/set_model"
    ] == ["available-pro"]


@pytest.mark.parametrize(
    "config,exception",
    [({"reply": "not JSON"}, ValueError), ({"stop_reason": "max_tokens"}, RuntimeError)],
)
def test_gemini_does_not_report_invalid_or_incomplete_tasks_as_success(tmp_path, config, exception):
    command, _ = native(tmp_path, **config)
    with pytest.raises(exception):
        gemini.complete(
            command, "a" * 100001, tmp_path, "available-pro", schema={"type": "object"}, timeout=5
        )


def test_gemini_cancellation_releases_the_native_connection(tmp_path):
    command, _ = native(tmp_path)
    with pytest.raises(CancelledError):
        gemini.complete(
            command, "task", tmp_path, "available-pro", cancelled=lambda: True, timeout=5
        )


def test_gemini_active_turn_cancellation_sends_session_cancel_and_reaps_peer(tmp_path, monkeypatch):
    from pathlib import Path

    active = tmp_path / "active-turn"
    command, log = native(tmp_path)
    script = Path(command[1])
    script.write_text(
        script.read_text()
        .replace(
            "  text = params['prompt'][0]['text']",
            "  text = params['prompt'][0]['text']\n"
            "  if text != '/about':\n"
            f"   Path({str(active)!r}).touch()\n"
            "   continue",
        )
        .replace(
            " elif method == 'session/set_model':",
            " elif method == 'session/cancel':\n  continue\n elif method == 'session/set_model':",
        )
        + "\nimport time\ntime.sleep(30)\n"
    )
    peers, sent = [], []
    original_peer = gemini.JsonPeer

    class RecordingPeer(original_peer):
        def __enter__(self):
            peer = super().__enter__()
            peers.append(peer)
            return peer

        def send(self, value, **kwargs):
            super().send(value, **kwargs)
            sent.append(value)

    monkeypatch.setattr(gemini, "JsonPeer", RecordingPeer)
    try:
        with pytest.raises(CancelledError):
            gemini.complete(
                command,
                "A running task to cancel",
                tmp_path,
                "available-pro",
                cancelled=active.is_file,
                timeout=5,
            )
        assert active.is_file(), "Cancellation must occur after the native prompt starts."
        assert [
            frame["params"]["prompt"]
            for frame in frames(log)
            if frame["method"] == "session/prompt"
        ] == [[{"type": "text", "text": "A running task to cancel"}]]
        assert sent[-1] == {
            "jsonrpc": "2.0",
            "method": "session/cancel",
            "params": {"sessionId": "s1"},
        }
        assert len(peers) == 1 and peers[0].managed.process.poll() is not None
        assert not peers[0]._reader.is_alive()
    finally:
        for peer in peers:
            if peer.managed.process.poll() is None:
                peer.managed.process.kill()
            peer.managed.process.wait(timeout=3)
            peer.managed.finish()
