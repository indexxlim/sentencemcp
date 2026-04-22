-- 문장 데이터 제작 시스템 DB 스키마

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password_hash VARCHAR NOT NULL,
    role VARCHAR(10) NOT NULL CHECK (role IN ('worker', 'admin')),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tasks (
    id SERIAL PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    description TEXT,
    topic VARCHAR(100),
    text_logic TEXT,             -- 문장 생성 프롬프트 로직 (AI에게 전달되는 지시사항)
    output_format TEXT,          -- 출력 형식 (예: 번호 | 문체 | 유형 | 문장)
    output_examples TEXT,        -- 출력 예시
    target_count INT DEFAULT 100,
    status VARCHAR(10) DEFAULT 'active' CHECK (status IN ('active', 'closed')),
    created_by INT REFERENCES users(id),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS task_assignments (
    id SERIAL PRIMARY KEY,
    task_id INT REFERENCES tasks(id) ON DELETE CASCADE,
    worker_id INT REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE(task_id, worker_id)
);

CREATE TABLE IF NOT EXISTS sentences (
    id SERIAL PRIMARY KEY,
    task_id INT REFERENCES tasks(id) ON DELETE SET NULL,
    worker_id INT REFERENCES users(id) ON DELETE SET NULL,
    prompt_input TEXT,
    ai_draft TEXT,
    final_text TEXT,
    ai_review TEXT,
    quality_score FLOAT,
    similarity_score FLOAT,          -- 114 데이터셋과의 최대 코사인 유사도 (0~1)
    similar_sentence TEXT,           -- 가장 유사한 114 문장
    output_prompt TEXT,
    source_type VARCHAR(10) DEFAULT 'manual' CHECK (source_type IN ('manual', 'template', 'document')),
    source_filename TEXT,            -- 문서 업로드 시 파일명
    vector_store_id VARCHAR(100),    -- OpenAI 벡터스토어 ID (문서 기반 생성 시)
    status VARCHAR(15) DEFAULT 'draft'
        CHECK (status IN ('draft', 'submitted', 'approved', 'rejected')),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS prompt_templates (
    id SERIAL PRIMARY KEY,
    task_id INT REFERENCES tasks(id) ON DELETE CASCADE,  -- NULL이면 전체 공통
    title VARCHAR(100) NOT NULL,
    content TEXT NOT NULL,
    created_by INT REFERENCES users(id),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS prompt_history (
    id SERIAL PRIMARY KEY,
    task_id INT REFERENCES tasks(id) ON DELETE CASCADE,
    worker_id INT REFERENCES users(id) ON DELETE CASCADE,
    prompt_input TEXT,
    output_prompt TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chat_logs (
    id SERIAL PRIMARY KEY,
    sentence_id INT REFERENCES sentences(id) ON DELETE CASCADE,
    worker_id INT REFERENCES users(id),
    role VARCHAR(10) NOT NULL CHECK (role IN ('user', 'assistant')),
    model VARCHAR(50),
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ai_logs (
    id SERIAL PRIMARY KEY,
    sentence_id INT REFERENCES sentences(id) ON DELETE CASCADE,
    model VARCHAR(50),
    role VARCHAR(15),
    tokens_used INT,
    created_at TIMESTAMP DEFAULT NOW()
);

-- updated_at 자동 갱신 트리거
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS sentences_updated_at ON sentences;
CREATE TRIGGER sentences_updated_at
    BEFORE UPDATE ON sentences
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();
