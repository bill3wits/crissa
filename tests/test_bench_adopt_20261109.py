"""A bench learns a take added after it started (the User 11-09: "the clip title says down, it is playing up")."""
import ast, json, os, types
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "scripts/house-conductor.py").read_text()


def _fn(name, ns):
    for n in ast.parse(SRC).body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            exec(compile(ast.Module([n], []), name, "exec"), ns)
    return ns[name]


def _world(tmp, rows_known, inv_rows, bench=True):
    film = tmp / "f.mp4"; film.write_bytes(b"x")
    (tmp / "inventory.json").write_text(json.dumps({"clips": inv_rows}))
    acts = []
    ns = {"IS_BENCH": bench, "os": os, "json": json, "POSE_DIR": tmp, "film_path": lambda row, key="": (tmp / row["file"]) if (tmp / row["file"]).is_file() else None,
          "action": lambda *a: acts.append(a), "STATE": {"seq": types.SimpleNamespace(here=None)}}
    import threading
    lib = types.SimpleNamespace(rows=dict(rows_known), _lock=threading.Lock(), frames=lambda k: None if k not in rows_known else [1])
    ph = types.SimpleNamespace(lib=lib, seq=types.SimpleNamespace(graph=types.SimpleNamespace(clips=dict(rows_known))))
    return ns, ph, acts


def test_adopts_a_new_row_on_a_bench(tmp_path):
    ns, ph, acts = _world(tmp_path, {"a": {"file": "f.mp4"}}, {"a": {"file": "f.mp4"}, "new": {"file": "f.mp4"}})
    assert _fn("adopt_new_clip", ns)(ph, "new") is True
    assert "new" in ph.lib.rows and "new" in ph.seq.graph.clips and acts


def test_known_clip_unchanged_and_missing_film_refused(tmp_path):
    ns, ph, _ = _world(tmp_path, {"a": {"file": "f.mp4"}}, {"a": {"file": "f.mp4"}, "nofilm": {"file": "gone.mp4"}})
    f = _fn("adopt_new_clip", ns)
    assert f(ph, "a") is False and f(ph, "nofilm") is False and f(ph, "ghost") is False


def test_not_on_the_wall_and_kill_switch(tmp_path, monkeypatch):
    ns, ph, _ = _world(tmp_path, {}, {"new": {"file": "f.mp4"}}, bench=False)
    assert _fn("adopt_new_clip", ns)(ph, "new") is False
    ns, ph, _ = _world(tmp_path, {}, {"new": {"file": "f.mp4"}})
    monkeypatch.setenv("HOUSE_BENCH_ADOPT_CLIPS", "0")
    assert _fn("adopt_new_clip", ns)(ph, "new") is False


def test_refusal_is_said_in_words(tmp_path):
    ns, ph, _ = _world(tmp_path, {"a": {"file": "f.mp4"}}, {})
    msg = _fn("play_refusal", ns)(ph, "ghost")
    assert "not in this bench's library" in msg and "restart the bench" in msg
