# SPDX-License-Identifier: MPL-2.0
import json
from dataclasses import replace

from corinthos.engine import api
from corinthos.engine.execution_context import ExecutionContext, new_id
from corinthos.engine.store import EngineStore
from corinthos.engine.telemetry import Telemetry


def test_large_report_keeps_totals_and_bounds_desktop_details(tmp_path):
    store = EngineStore.initialize(tmp_path)
    context = ExecutionContext(store.project_id, new_id(), str(tmp_path))
    store.new_run(context)
    with Telemetry(store.database, queue_size=4096) as collector:
        for index in range(150):
            with collector.operation(
                replace(context, agent_run_id=new_id()), "provider"
            ) as operation:
                collector.usage(
                    operation, request_id=str(index), provider="fixture", source="unknown"
                )
        collector.flush()
    value = api.report(tmp_path, context.run_id)
    assert value["usage"]["unknown_calls"] == 150
    assert value["detail_counts"]["agents"] == 150
    assert value["details_truncated"]
    assert len(json.dumps(value, ensure_ascii=True).encode()) < 50_100
    assert api.status(tmp_path)["project_id"] == store.project_id
