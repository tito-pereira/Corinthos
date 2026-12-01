# SPDX-License-Identifier: MPL-2.0
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

from corinthos.provider_adapters import grok

_SERVER = r"""
import json,sys
from pathlib import Path
config = CONFIG
log = Path(LOG)
def record(value):
 with log.open('a') as stream: stream.write(json.dumps(value)+'\n')
def emit(value):
 print(json.dumps(value), flush=True)
args = sys.argv[1:]
assert '--no-auto-update' in args
if '--prompt-file' in args:
 path = Path(args[args.index('--prompt-file')+1])
 assert path.suffix == '.txt'
 text = path.read_text(encoding='utf-8')
 assert len(text) == 100001
 model = args[args.index('--model')+1]
 assert model == 'available-grok'
 assert '--always-approve' in args and args[args.index('--output-format')+1] == 'json'
 record({'prompt_file':str(path),'length':len(text),'model':model,'cwd':args[args.index('--cwd')+1]})
 result = {'text':'Native coding task completed','stopReason':config.get('stop_reason','end_turn'),'usage':{'input_tokens':12,'output_tokens':7}}
 if '--json-schema' in args:
  assert json.loads(args[args.index('--json-schema')+1]) == {'type':'object'}
  result['structuredOutput'] = {'status':'success','report':'Actual native structured result'}
  if 'schema_error' in config: result['structuredOutputError'] = 'Native schema failed' if config['schema_error'] is True else config['schema_error']
 emit(result)
 sys.exit(0)
assert args[-2:] == ['agent','stdio']
authenticated = not config.get('signed_out',False)
auth_id = None
for line in sys.stdin:
 request = json.loads(line); record(request)
 method,params = request['method'],request.get('params',{})
 if method == 'initialize':
  assert params['protocolVersion'] == 1 and params['clientCapabilities']['terminal'] is False
  result = {'protocolVersion':1,'authMethods':[{'id':'grok.com','name':'Grok'}]}
 elif method == '_x.ai/auth/check_subscription':
  result = {'authenticated':authenticated,'meta':{'auth_mode':'oidc','subscription_tier':config.get('tier','SuperGrok Heavy'),'gate':{'message':'Native restricted'} if config.get('gate') else None} if authenticated else None}
 elif method == '_x.ai/auth/info':
  result = {'methodId':config.get('method','cached_token'),'principalId':'opaque-principal','email':'never-retain@example.invalid'}
 elif method == '_x.ai/models/list':
  result = {'result':{'currentModelId':'available-grok','availableModels':[{'modelId':'available-grok','name':'Available Grok'}]}}
  if config.get('catalog_error'): result = {'error':{'message':'Catalog unavailable'}}
 elif method == '_x.ai/billing':
  result = {'subscription_tier':config.get('tier','SuperGrok Heavy'),'on_demand_enabled':True,'config':{'creditUsagePercent':config.get('percentage',40),'currentPeriod':{'type':'USAGE_PERIOD_TYPE_WEEKLY','start':'2026-12-01T00:00:00Z','end':'2026-12-08T00:00:00Z'}}}
 elif method == 'authenticate':
  assert params['methodId'] == 'grok.com'
  auth_id = request['id']; continue
 elif method == '_x.ai/auth/get_url':
  result = {'auth_url':'https://auth.x.ai/native-consent','mode':'loopback'}
  emit({'jsonrpc':'2.0','id':request['id'],'result':result})
  authenticated = True
  emit({'jsonrpc':'2.0','id':auth_id,'result':{}})
  continue
 else:
  raise AssertionError('Unexpected method '+method)
 emit({'jsonrpc':'2.0','id':request['id'],'result':result})
"""


def native(tmp_path, **config):
    script = tmp_path / "grok.py"
    log = tmp_path / "wire.jsonl"
    script.write_text(
        _SERVER.replace("CONFIG", f"json.loads({json.dumps(config)!r})").replace(
            "LOG", repr(str(log))
        )
    )
    return [sys.executable, str(script)], log


def frames(log):
    return [json.loads(line) for line in log.read_text().splitlines()]


def test_grok_native_subscription_catalog_and_billing_have_distinct_envelopes(tmp_path):
    command, log = native(tmp_path)
    result = grok.probe(command, tmp_path, timeout=5)
    assert result["authenticated"] and result["eligible"]
    assert result["plan"] == "SuperGrok Heavy"
    assert result["account_id"] == "opaque-principal"
    assert result["models"][0]["id"] == "available-grok"
    assert result["usage"] == [
        {
            "label": "Weekly included allowance",
            "used_percent": 40,
            "window_minutes": 10080,
            "resets_at": datetime.fromisoformat("2026-12-08T00:00:00+00:00").timestamp(),
            "model_id": None,
        }
    ]
    assert "never-retain" not in json.dumps(result)
    assert all("token" not in frame["method"].casefold() for frame in frames(log))
    assert all(frame["method"] != "session/prompt" for frame in frames(log))


@pytest.mark.parametrize(
    "config,eligible",
    [
        ({"tier": "Free"}, False),
        ({"tier": "Future plan"}, None),
        ({"method": "xai.api_key"}, False),
    ],
)
def test_grok_paid_access_requires_known_subscription_and_native_account(
    tmp_path, config, eligible
):
    command, _ = native(tmp_path, **config)
    assert grok.probe(command, tmp_path, timeout=5)["eligible"] is eligible


def test_grok_access_gate_blocks_execution_without_relabeling_paid_account(tmp_path):
    command, _ = native(tmp_path, gate=True)
    result = grok.probe(command, tmp_path, timeout=5)
    assert result["eligible"] is True
    assert result["ordinary_usage_allowed"] is False


def test_grok_explicit_login_uses_native_url_without_exporting_tokens(tmp_path):
    command, log = native(tmp_path, signed_out=True)
    assert grok.probe(command, tmp_path, timeout=5)["authenticated"] is False
    assert all(frame["method"] != "authenticate" for frame in frames(log))
    log.unlink()
    urls = []
    assert (
        grok.probe(command, tmp_path, login=True, on_login=urls.append, timeout=5)["eligible"]
        is True
    )
    assert urls == ["https://auth.x.ai/native-consent"]


@pytest.mark.parametrize("percentage", [120, float("nan"), None])
def test_grok_malformed_or_absent_percentage_remains_unavailable(tmp_path, percentage):
    command, _ = native(tmp_path, percentage=percentage)
    result = grok.probe(command, tmp_path, timeout=5)
    assert result["eligible"] is True
    assert result["usage"] == []


def test_grok_catalog_extension_error_preserves_verified_paid_account(tmp_path):
    command, _ = native(tmp_path, catalog_error=True)
    result = grok.probe(command, tmp_path, timeout=5)
    assert result["authenticated"] and result["eligible"]
    assert result["models"] == []


@pytest.mark.parametrize("config", [{"tier": "Free"}, {"method": "xai.api_key"}])
def test_grok_ineligible_account_does_not_request_catalog_or_billing(tmp_path, config):
    command, log = native(tmp_path, catalog_error=True, **config)
    result = grok.probe(command, tmp_path, timeout=5)
    assert result["authenticated"] and result["eligible"] is False
    assert result["models"] == [] and result["usage"] == []
    assert all(
        frame["method"] not in {"_x.ai/models/list", "_x.ai/billing"} for frame in frames(log)
    )


def test_grok_long_prompt_uses_owned_file_and_selected_native_model(tmp_path):
    command, log = native(tmp_path)
    result = grok.complete(
        command, "a" * 100001, tmp_path, "available-grok", schema={"type": "object"}, timeout=5
    )
    assert result["structured_output"] == {
        "status": "success",
        "report": "Actual native structured result",
    }
    assert result["model"] is None
    assert result["usage"] == {"input_tokens": 12, "output_tokens": 7}
    recorded = frames(log)[0]
    assert recorded["model"] == "available-grok" and recorded["length"] == 100001
    assert Path(recorded["cwd"]) == tmp_path
    assert not Path(recorded["prompt_file"]).exists()


@pytest.mark.parametrize(
    "config", [{"schema_error": True}, {"schema_error": ""}, {"stop_reason": "max_tokens"}]
)
def test_grok_incomplete_or_invalid_structured_result_is_not_success(tmp_path, config):
    command, _ = native(tmp_path, **config)
    with pytest.raises((ValueError, RuntimeError)):
        grok.complete(
            command, "a" * 100001, tmp_path, "available-grok", schema={"type": "object"}, timeout=5
        )
