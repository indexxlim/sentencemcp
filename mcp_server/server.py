"""MCP 서버 — PostgreSQL DB 조회/관리 tools 제공"""
import sys
import os

# 부모 디렉토리를 path에 추가해 database, services 임포트 가능하게
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp.server.fastmcp import FastMCP
from database import init_db
from services import db_service

mcp = FastMCP("makingdata-db")
init_db()


@mcp.tool()
def query_sentences(
    task_id: int = None,
    worker_id: int = None,
    status: str = None,
) -> list[dict]:
    """DB에서 문장 목록을 조회합니다.

    Args:
        task_id: Task ID 필터 (선택)
        worker_id: 작업자 ID 필터 (선택)
        status: 상태 필터 - draft/submitted/approved/rejected (선택)
    """
    rows = db_service.get_sentences(task_id=task_id, worker_id=worker_id, status=status)
    # datetime 직렬화
    for r in rows:
        if r.get("created_at"):
            r["created_at"] = str(r["created_at"])
    return rows


@mcp.tool()
def get_worker_stats() -> list[dict]:
    """모든 작업자의 통계 (제출/승인/반려 수, 평균 품질 점수)를 반환합니다."""
    rows = db_service.get_worker_stats()
    for r in rows:
        if r.get("avg_score"):
            r["avg_score"] = float(r["avg_score"])
    return rows


@mcp.tool()
def get_tasks(status: str = None) -> list[dict]:
    """Task 목록을 반환합니다.

    Args:
        status: 'active' 또는 'closed' 필터 (선택)
    """
    rows = db_service.list_tasks(status=status)
    for r in rows:
        if r.get("created_at"):
            r["created_at"] = str(r["created_at"])
    return rows


@mcp.tool()
def approve_sentence(sentence_id: int, approved: bool) -> dict:
    """문장 승인 또는 반려 처리합니다.

    Args:
        sentence_id: 문장 ID
        approved: True면 승인, False면 반려
    """
    new_status = "approved" if approved else "rejected"
    db_service.update_sentence_status(sentence_id, new_status)
    return {"sentence_id": sentence_id, "status": new_status}


@mcp.tool()
def get_task_detail(task_id: int) -> dict:
    """특정 Task의 상세 정보(제목, 주제, text_logic 포함)를 반환합니다."""
    task = db_service.get_task(task_id)
    if not task:
        return {"error": f"task_id={task_id} 없음"}
    return task


if __name__ == "__main__":
    mcp.run()
