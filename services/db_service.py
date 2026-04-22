from typing import Optional
from database import get_conn
from auth import hash_password


# ── Users ──────────────────────────────────────────────────────────────────────

def get_user_by_username(username: str) -> Optional[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, password_hash, role FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
            if row:
                return dict(zip(["id", "username", "password_hash", "role"], row))
    return None


def create_user(username: str, password: str, role: str = "worker") -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s) RETURNING id",
                (username, hash_password(password), role),
            )
            return cur.fetchone()[0]


def list_workers() -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, created_at FROM users WHERE role = 'worker' ORDER BY id")
            cols = ["id", "username", "created_at"]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


# ── Tasks ──────────────────────────────────────────────────────────────────────

def create_task(title: str, description: str, topic: str, text_logic: str,
                output_format: str, output_examples: str,
                target_count: int, created_by: int) -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO tasks (title, description, topic, text_logic, output_format, output_examples, target_count, created_by)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (title, description, topic, text_logic, output_format or None, output_examples or None, target_count, created_by),
            )
            return cur.fetchone()[0]


def list_tasks(status: Optional[str] = None) -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            query = """
                SELECT t.id, t.title, t.description, t.topic, t.text_logic, t.output_format, t.output_examples,
                       t.target_count, t.status, t.created_at,
                       COUNT(DISTINCT ta.worker_id) AS assigned_count,
                       COUNT(DISTINCT s.id) AS sentence_count
                FROM tasks t
                LEFT JOIN task_assignments ta ON ta.task_id = t.id
                LEFT JOIN sentences s ON s.task_id = t.id
            """
            args = []
            if status:
                query += " WHERE t.status = %s"
                args.append(status)
            query += " GROUP BY t.id ORDER BY t.id DESC"
            cur.execute(query, args)
            cols = ["id", "title", "description", "topic", "text_logic", "output_format", "output_examples",
                    "target_count", "status", "created_at", "assigned_count", "sentence_count"]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def get_task(task_id: int) -> Optional[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, title, description, topic, text_logic, output_format, output_examples, target_count, status FROM tasks WHERE id = %s",
                (task_id,),
            )
            row = cur.fetchone()
            if row:
                return dict(zip(["id", "title", "description", "topic", "text_logic", "output_format", "output_examples", "target_count", "status"], row))
    return None


def update_task_status(task_id: int, status: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE tasks SET status = %s WHERE id = %s", (status, task_id))


def delete_task(task_id: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tasks WHERE id = %s AND status = 'closed'", (task_id,))


def assign_worker_to_task(task_id: int, worker_id: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO task_assignments (task_id, worker_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (task_id, worker_id),
            )


def get_worker_tasks(worker_id: int) -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT t.id, t.title, t.topic, t.text_logic, t.target_count, t.status,
                          COUNT(s.id) AS my_count
                   FROM task_assignments ta
                   JOIN tasks t ON t.id = ta.task_id
                   LEFT JOIN sentences s ON s.task_id = t.id AND s.worker_id = %s
                   WHERE ta.worker_id = %s
                   GROUP BY t.id ORDER BY t.id DESC""",
                (worker_id, worker_id),
            )
            cols = ["id", "title", "topic", "text_logic", "target_count", "status", "my_count"]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


# ── Prompt Templates ───────────────────────────────────────────────────────────

def create_template(task_id: int, title: str, content: str, created_by: int) -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO prompt_templates (task_id, title, content, created_by)
                   VALUES (%s, %s, %s, %s) RETURNING id""",
                (task_id, title, content, created_by),
            )
            return cur.fetchone()[0]


def save_prompt_history(task_id: int, worker_id: int, prompt_input: str, output_prompt: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO prompt_history (task_id, worker_id, prompt_input, output_prompt)
                   VALUES (%s, %s, %s, %s)""",
                (task_id, worker_id, prompt_input or None, output_prompt or None),
            )


def get_prompt_history(task_id: int, worker_id: int, limit: int = 10) -> list[str]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT DISTINCT ON (prompt_input) prompt_input
                   FROM prompt_history
                   WHERE task_id = %s AND worker_id = %s AND prompt_input IS NOT NULL
                   ORDER BY prompt_input, created_at DESC
                   LIMIT %s""",
                (task_id, worker_id, limit),
            )
            return [row[0] for row in cur.fetchall()]


def get_output_prompt_history(task_id: int, worker_id: int, limit: int = 5) -> list[str]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT DISTINCT ON (output_prompt) output_prompt
                   FROM prompt_history
                   WHERE task_id = %s AND worker_id = %s AND output_prompt IS NOT NULL
                   ORDER BY output_prompt, created_at DESC
                   LIMIT %s""",
                (task_id, worker_id, limit),
            )
            return [row[0] for row in cur.fetchall()]


def list_templates(task_id: int) -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, title, content FROM prompt_templates WHERE task_id = %s ORDER BY id",
                (task_id,),
            )
            return [dict(zip(["id", "title", "content"], row)) for row in cur.fetchall()]


def delete_template(template_id: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM prompt_templates WHERE id = %s", (template_id,))


# ── Sentences ──────────────────────────────────────────────────────────────────

def create_sentence_draft(
    task_id: int,
    worker_id: int,
    prompt_input: str,
    ai_draft: str,
    source_type: str = "manual",
    source_filename: str = "",
    vector_store_id: str = "",
    output_prompt: str = "",
) -> int:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO sentences
                   (task_id, worker_id, prompt_input, ai_draft, source_type, source_filename, vector_store_id, output_prompt, status)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'draft') RETURNING id""",
                (task_id, worker_id, prompt_input, ai_draft,
                 source_type, source_filename or None, vector_store_id or None, output_prompt or None),
            )
            return cur.fetchone()[0]


def submit_sentence(sentence_id: int, final_text: str, ai_review: str,
                    quality_score: float, similarity_score: float = 0.0, similar_sentence: str = ""):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE sentences
                   SET final_text = %s, ai_review = %s, quality_score = %s,
                       similarity_score = %s, similar_sentence = %s, status = 'submitted'
                   WHERE id = %s""",
                (final_text, ai_review, quality_score, similarity_score, similar_sentence or None, sentence_id),
            )


def delete_sentence(sentence_id: int, worker_id: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM sentences WHERE id = %s AND worker_id = %s",
                (sentence_id, worker_id),
            )


def delete_sentences_bulk(sentence_ids: list[int], worker_id: int):
    if not sentence_ids:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM sentences WHERE id = ANY(%s) AND worker_id = %s",
                (sentence_ids, worker_id),
            )


def update_sentence_similarity(sentence_id: int, sim_score: float, similar_sentence: str = None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE sentences SET similarity_score = %s, similar_sentence = %s WHERE id = %s",
                (sim_score, similar_sentence, sentence_id),
            )


def get_sentence(sentence_id: int) -> Optional[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.id, s.task_id, s.worker_id, s.ai_draft, s.final_text,
                       s.similarity_score, s.similar_sentence, s.status
                FROM sentences s WHERE s.id = %s
            """, (sentence_id,))
            row = cur.fetchone()
            if not row:
                return None
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))


def update_sentence_status(sentence_id: int, status: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE sentences SET status = %s WHERE id = %s", (status, sentence_id))


def get_sentences(task_id: Optional[int] = None, worker_id: Optional[int] = None,
                  status: Optional[str] = None) -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            query = """
                SELECT s.id, s.task_id, s.worker_id, u.username,
                       s.prompt_input, s.ai_draft, s.final_text,
                       s.ai_review, s.quality_score, s.similarity_score, s.similar_sentence,
                       s.status, s.created_at
                FROM sentences s
                JOIN users u ON u.id = s.worker_id
            """
            conds, args = [], []
            if task_id:
                conds.append("s.task_id = %s"); args.append(task_id)
            if worker_id:
                conds.append("s.worker_id = %s"); args.append(worker_id)
            if status:
                conds.append("s.status = %s"); args.append(status)
            if conds:
                query += " WHERE " + " AND ".join(conds)
            query += " ORDER BY s.id DESC"
            cur.execute(query, args)
            cols = ["id", "task_id", "worker_id", "username",
                    "prompt_input", "ai_draft", "final_text",
                    "ai_review", "quality_score", "similarity_score", "similar_sentence",
                    "status", "created_at"]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def get_worker_stats() -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT u.id, u.username,
                          COUNT(s.id) AS total,
                          COUNT(s.id) FILTER (WHERE s.status = 'submitted') AS submitted,
                          COUNT(s.id) FILTER (WHERE s.status = 'approved') AS approved,
                          COUNT(s.id) FILTER (WHERE s.status = 'rejected') AS rejected,
                          ROUND(AVG(s.quality_score)::numeric, 3) AS avg_score
                   FROM users u
                   LEFT JOIN sentences s ON s.worker_id = u.id
                   WHERE u.role = 'worker'
                   GROUP BY u.id ORDER BY u.id"""
            )
            cols = ["id", "username", "total", "submitted", "approved", "rejected", "avg_score"]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def log_chat(sentence_id: int, worker_id: int, role: str, model: str, content: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO chat_logs (sentence_id, worker_id, role, model, content) VALUES (%s, %s, %s, %s, %s)",
                (sentence_id, worker_id, role, model, content),
            )


def log_ai_call(sentence_id: int, model: str, role: str, tokens_used: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO ai_logs (sentence_id, model, role, tokens_used) VALUES (%s, %s, %s, %s)",
                (sentence_id, model, role, tokens_used),
            )
