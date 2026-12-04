import json
import threading

import app as A


def test_files_saved_at_the_same_moment_all_succeed(tmp_path):
    path, failed, go = tmp_path / "config.json", [], threading.Barrier(8)

    def save(n):
        go.wait()
        for _ in range(40):
            try:
                A._write_private(path, json.dumps({"n": n}))
            except OSError as e:
                failed.append(e)

    threads = [threading.Thread(target=save, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not failed
    assert json.loads(path.read_text())["n"] in range(8)
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]
