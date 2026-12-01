# SPDX-License-Identifier: MPL-2.0
import json
import sqlite3
import sys
from pathlib import Path

from corinthos.engine.store import EngineStore
from corinthos.engine.workflow import CoreEngine


def test_parallel_groups_keep_process_graph_checkpoint_and_usage_bindings(
    tmp_path, eligible_provider
):
    project = tmp_path / "project"
    project.mkdir()
    rendezvous = tmp_path / "rendezvous"
    rendezvous.mkdir()
    provider = tmp_path / "provider.py"
    provider.write_text(
        "import json,sys,time\nfrom pathlib import Path\n"
        "request=json.load(sys.stdin)\n"
        "root=Path(request['worktree']).resolve()\n"
        "assert root==Path.cwd().resolve()\n"
        "name=root.name\n"
        "assert name in ('alpha','beta')\n"
        "assert request['task']['title']==name\n"
        "assert (root/'only_here.py').read_text().find(name)>=0\n"
        "assert 'Ponytail' in request['instructions']\n"
        "for receipt in request['action_receipts'].values():\n"
        "    assert Path(receipt['binding']['worktree']).resolve()==root\n"
        "if request['stage']=='implement-feature':\n"
        "    shared=Path(sys.argv[1]);(shared/name).write_text('started')\n"
        "    deadline=time.monotonic()+30\n"
        "    while len(list(shared.iterdir()))<2:\n"
        "        assert time.monotonic()<deadline,'parallel peer did not start'\n"
        "        time.sleep(.02)\n"
        "    (root/'completed.txt').write_text(name)\n"
        "n=11 if name=='alpha' else 23\n"
        "out=1 if name=='alpha' else 2\n"
        "print(json.dumps({'status':'success','report':name+' '+request['stage'],"
        "'usage':{'source':'reported','scope':'call','input_tokens':n,'output_tokens':out}}))\n",
        encoding="utf-8",
    )
    store = EngineStore.initialize(project)
    idea = store.add("idea", title="Parallel proof")
    groups, tasks = [], []
    for name in ("alpha", "beta"):
        worktree = tmp_path / name
        worktree.mkdir()
        (worktree / "only_here.py").write_text(
            f"def {name}():\n    return '{name}'\n", encoding="utf-8"
        )
        group = store.add("group", idea_id=idea["id"], title=name, worktree=str(worktree))
        groups.append(group)
        tasks.append(
            store.add("task", group_id=group["id"], title=name, description=f"Preserve {name}")
        )

    with CoreEngine(project) as engine:
        result = engine.run_groups(
            [group["id"] for group in groups],
            [sys.executable, str(provider), str(rendezvous)],
            timeout=45,
        )
        report = engine.performance(result["run_id"])
    assert result["status"] == "success"
    assert len(result["groups"]) == 2
    assert all(store.get("task", task["id"])["status"] == "accepted" for task in tasks)
    assert {path.name for path in rendezvous.iterdir()} == {"alpha", "beta"}
    assert report["usage"]["call_count"] == 8
    assert report["usage"]["reported"]["total_tokens"] == 148

    with store.connect() as db:
        requests = [json.loads(row[0]) for row in db.execute("SELECT payload FROM engine_requests")]
        usage = [
            (row[0], json.loads(row[1]))
            for row in db.execute(
                "SELECT group_id,payload FROM telemetry_events WHERE kind='usage'"
            )
        ]
    assert len(requests) == 8
    graph_directories = set()
    for group, task in zip(groups, tasks, strict=True):
        selected = [request for request in requests if request["group"]["id"] == group["id"]]
        assert len(selected) == 4
        assert all(request["task"]["id"] == task["id"] for request in selected)
        assert all(request["execution"]["group_id"] == group["id"] for request in selected)
        assert all(Path(request["worktree"]) == Path(group["worktree"]) for request in selected)
        assert (Path(group["worktree"]) / "completed.txt").read_text() == group["title"]
        graph_directories.update(
            Path(request["graph"]["snapshot"]["graph_path"]).parents[2] for request in selected
        )
        observations = [value for group_id, value in usage if group_id == group["id"]]
        assert len(observations) == 4
        assert {value["input_tokens"] for value in observations} == (
            {11} if group["title"] == "alpha" else {23}
        )
    assert len(graph_directories) == 2
    with sqlite3.connect(store.base / "checkpoints.sqlite3") as db:
        threads = {row[0] for row in db.execute("SELECT DISTINCT thread_id FROM checkpoints")}
    assert threads == {result["run_id"] + ":" + group["id"] for group in groups}
