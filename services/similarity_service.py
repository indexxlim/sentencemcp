"""
114 데이터셋 유사도 검사 서비스
SPLADE (yjoonjang/splade-ko-v1) + scipy sparse matrix
"""
from pathlib import Path
import numpy as np
import scipy.sparse as sp
import torch
from transformers import AutoTokenizer, AutoModelForMaskedLM

BASE_DIR = Path(__file__).parent.parent / "data" / "114"
MATRIX_FILE = BASE_DIR / "splade_matrix.npz"
SENTENCES_FILE = BASE_DIR / "splade_sentences.txt"
MODEL_NAME = "yjoonjang/splade-ko-v1"
SIMILARITY_THRESHOLD = 0.5

_tokenizer = None
_model = None
_device = "cpu"
_matrix: sp.csr_matrix | None = None
_sentences: list[str] = []
_filenames: list[str] = []


def init_similarity():
    global _tokenizer, _model, _device, _matrix, _sentences, _filenames

    if not MATRIX_FILE.exists() or not SENTENCES_FILE.exists():
        print(f"[similarity] SPLADE DB 없음 ({MATRIX_FILE}) — 유사도 검사 비활성화")
        return

    try:
        _device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"[similarity] SPLADE 모델 로드: {MODEL_NAME} (device={_device})")
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
        _model = AutoModelForMaskedLM.from_pretrained(MODEL_NAME).to(_device).eval()

        print(f"[similarity] 희소 행렬 로드: {MATRIX_FILE}")
        _matrix = sp.load_npz(str(MATRIX_FILE))

        _filenames, _sentences = [], []
        with open(SENTENCES_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                if "\t" in line:
                    fname, text = line.split("\t", 1)
                    _filenames.append(fname)
                    _sentences.append(text)
                else:
                    _filenames.append("")
                    _sentences.append(line)

        print(f"[similarity] 로드 완료: {_matrix.shape[0]:,}개 문장")
    except Exception as e:
        print(f"[similarity] 초기화 실패: {e} — 유사도 검사 비활성화")
        _tokenizer = None
        _model = None
        _matrix = None


def _encode(text: str) -> np.ndarray:
    inputs = _tokenizer([text], return_tensors="pt", truncation=True,
                        max_length=256, padding=True).to(_device)
    with torch.no_grad():
        logits = _model(**inputs).logits
    attn = inputs["attention_mask"].unsqueeze(-1).float()
    vec = torch.max(torch.log1p(torch.relu(logits)) * attn, dim=1).values
    vec = vec.squeeze().cpu().numpy()
    norm = np.sqrt((vec ** 2).sum())
    if norm > 0:
        vec = vec / norm
    return vec


def check_similarity(text: str) -> tuple[float, str]:
    """
    114 데이터셋과의 최대 유사도 반환.
    Returns: (similarity_score 0~1, most_similar_sentence)
    DB 없으면 (0.0, "") 반환.
    """
    if _model is None or _matrix is None:
        return 0.0, ""

    vec = _encode(text)
    scores = _matrix.dot(vec)  # (n_sentences,)
    best_idx = int(scores.argmax())
    best_score = float(scores[best_idx])

    fname = _filenames[best_idx] if _filenames else ""
    sent = _sentences[best_idx] if _sentences else ""
    label = f"[{fname}] {sent}" if fname else sent

    return round(best_score, 4), label


def is_too_similar(similarity_score: float) -> bool:
    return similarity_score >= SIMILARITY_THRESHOLD
