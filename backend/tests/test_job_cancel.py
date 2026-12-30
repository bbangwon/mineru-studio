import threading
import time

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services.job_manager import job_manager
from backend.app.services.mineru_svc import MineruService

client = TestClient(app)


def _fake_job(task_id: str, status: str) -> dict:
    return {
        "task_id": task_id,
        "status": status,
        "progress_msg": "테스트 작업",
        "created_at": time.time(),
        "result": None,
        "error": None,
    }


def test_request_cancel_rejects_unknown_task():
    result = job_manager.request_cancel("job_missing_cancel")
    assert result == {"success": False, "reason": "not_found"}


def test_cancel_endpoint_marks_running_job():
    task_id = "job_test_cancel_running"
    job_manager.jobs_db[task_id] = _fake_job(task_id, "running")
    try:
        response = client.post(f"/api/etl/jobs/{task_id}/cancel")
        assert response.status_code == 200
        assert response.json()["status"] == "cancelling"
        assert job_manager.jobs_db[task_id]["cancel_requested"] is True
        assert job_manager._ensure_cancel_event(task_id).is_set()
    finally:
        job_manager.jobs_db.pop(task_id, None)
        job_manager._clear_cancel_state(task_id)


def test_cancel_endpoint_rejects_finished_job():
    task_id = "job_test_cancel_finished"
    job_manager.jobs_db[task_id] = _fake_job(task_id, "completed")
    try:
        response = client.post(f"/api/etl/jobs/{task_id}/cancel")
        assert response.status_code == 409
        assert "cancel_requested" not in job_manager.jobs_db[task_id]
    finally:
        job_manager.jobs_db.pop(task_id, None)
        job_manager._clear_cancel_state(task_id)


def test_process_etl_job_skips_parse_when_already_cancelled(tmp_path):
    task_id = "job_test_cancel_pending"
    job_manager.jobs_db[task_id] = _fake_job(task_id, "pending")
    job_manager._ensure_cancel_event(task_id).set()
    pdf_path = tmp_path / "doc.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")

    try:
        job_manager.process_etl_job(task_id, {"mode": "full"}, str(pdf_path))
        job = job_manager.jobs_db[task_id]
        assert job["status"] == "cancelled"
        assert job["result"] is None
    finally:
        job_manager.jobs_db.pop(task_id, None)
        job_manager._clear_cancel_state(task_id)


def test_run_mineru_cli_can_be_cancelled(tmp_path):
    script = tmp_path / "fake_mineru.sh"
    script.write_text("#!/bin/sh\nsleep 60\n", encoding="utf-8")
    script.chmod(0o755)

    svc = MineruService()
    svc.mineru_kit_cmd = str(script)

    pdf_path = tmp_path / "doc.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    started = threading.Event()
    cancel_event = threading.Event()
    result = {}

    def run():
        result["value"] = svc._run_mineru_cli(
            pdf_path,
            output_dir,
            None,
            None,
            "basic",
            "auto",
            cancel_event=cancel_event,
            on_proc_start=lambda proc: started.set(),
        )

    worker = threading.Thread(target=run)
    worker.start()
    try:
        assert started.wait(timeout=10)
        # Popen 직후 취소 요청: 워커가 1초 주기로 확인해 프로세스 그룹을 종료해야 합니다.
        time.sleep(0.2)
        cancel_event.set()
        worker.join(timeout=15)
        assert not worker.is_alive()
        _, _, error, cancelled = result["value"]
        assert cancelled is True
        assert "중단" in (error or "")
        assert not list(output_dir.glob(".tmp_*.zip"))
        assert not list(output_dir.glob(".tmp_run_*"))
    finally:
        cancel_event.set()
        worker.join(timeout=5)
