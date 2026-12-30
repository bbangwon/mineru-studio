import threading

from backend.app.services.mineru_progress import MineruProgressTracker
from backend.app.services.mineru_svc import MineruService


def test_tracker_reports_window_and_tqdm_progress():
    tracker = MineruProgressTracker()

    snap = tracker.feed(
        "Hybrid processing-window run. page_count=231, window_size=64, total_windows=4\n"
        "Hybrid processing window 1/4: pages 1-64/231 (64 pages)\n"
    )
    assert snap is not None
    assert snap["pct"] == 0
    assert "윈도우 1/4" in snap["msg"]
    assert "(1~64p)" in snap["msg"]

    snap = tracker.feed("Table-wireless Predict:  50%|#####| 32/64 [00:01<00:01, 10.0it/s]\r")
    assert snap is not None
    assert 0 < snap["pct"] < 25
    assert "표 인식(무선) 32/64" in snap["msg"]

    snap = tracker.feed("Hybrid processing window 2/4: pages 65-128/231 (64 pages)\n")
    assert snap is not None
    assert snap["pct"] == 25
    assert "윈도우 2/4" in snap["msg"]

    final = tracker.finish()
    assert final["pct"] == 100
    assert "완료" in final["msg"]


def test_tracker_handles_split_lines_and_hides_page_range():
    tracker = MineruProgressTracker(include_page_range=False)
    tracker.feed("Hybrid processing-window run. page_count=10, window_size=5, total_windows=2\n")

    snap = tracker.feed("Hybrid processing window 1/2: pages 1-5/10 (5 pages)\nTable Pred")
    assert snap is not None
    assert "윈도우 1/2" in snap["msg"]
    assert "(1~5p)" not in snap["msg"]

    snap = tracker.feed("ict:  60%|######| 3/5 [00:01<00:00, 3.00it/s]\r")
    assert snap is not None
    assert "표 인식 3/5" in snap["msg"]


def test_run_mineru_cli_streams_progress(tmp_path):
    script = tmp_path / "fake_mineru_progress.sh"
    script.write_text(
        "#!/bin/sh\n"
        "out=''\n"
        "prev=''\n"
        "for arg in \"$@\"; do\n"
        "  if [ \"$prev\" = '-o' ]; then out=\"$arg\"; fi\n"
        "  prev=\"$arg\"\n"
        "done\n"
        "echo 'Hybrid processing-window run. page_count=4, window_size=2, total_windows=2'\n"
        "echo 'Hybrid processing window 1/2: pages 1-2/4 (2 pages)'\n"
        "printf 'Table Predict:  50%%|##| 5/10 [00:01<00:01, 5.00it/s]\\r'\n"
        "sleep 0.6\n"
        "printf 'Table Predict: 100%%|####| 10/10 [00:02<00:00, 5.00it/s]\\r\\n'\n"
        "echo 'Hybrid processing window 2/2: pages 3-4/4 (2 pages)'\n"
        "sleep 0.6\n"
        "echo 'model_list infer finished, file_suffix=pdf, pages=4, cost=2.0s, speed=2.0 page/s'\n"
        "if [ -n \"$out\" ]; then : > \"$out\"; fi\n",
        encoding="utf-8",
    )
    script.chmod(0o755)

    svc = MineruService()
    svc.mineru_kit_cmd = str(script)

    pdf_path = tmp_path / "doc.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    snapshots = []
    result = {}

    def run():
        result["value"] = svc._run_mineru_cli(
            pdf_path,
            output_dir,
            None,
            None,
            "basic",
            "auto",
            progress_cb=snapshots.append,
        )

    worker = threading.Thread(target=run)
    worker.start()
    worker.join(timeout=20)
    assert not worker.is_alive()

    zip_path, _, error, cancelled = result["value"]
    assert cancelled is False
    assert error is None
    assert zip_path is not None and zip_path.exists()
    assert snapshots
    assert any("윈도우 1/2" in s["msg"] for s in snapshots)
    assert any("윈도우 2/2" in s["msg"] for s in snapshots)
    assert snapshots[-1]["pct"] == 100
