"""
data/114/sentences.txt → SPLADE 희소 벡터 DB 구축
모델: yjoonjang/splade-ko-v1
저장: data/114/splade_matrix.npz (scipy sparse, L2 정규화)
"""
from pathlib import Path
import numpy as np
import scipy.sparse as sp
import torch
from transformers import AutoTokenizer, AutoModelForMaskedLM
from tqdm import tqdm

SENTENCES_FILE = Path(__file__).parent.parent / "data" / "114" / "sentences.txt"
SPLADE_DIR = Path(__file__).parent.parent / "data" / "114"
MATRIX_FILE = SPLADE_DIR / "splade_matrix.npz"
SENTENCES_OUT = SPLADE_DIR / "splade_sentences.txt"
MODEL_NAME = "yjoonjang/splade-ko-v1"
BATCH_SIZE = 64


def encode_splade(texts: list[str], tokenizer, model, device) -> np.ndarray:
    inputs = tokenizer(texts, return_tensors="pt", truncation=True,
                       max_length=256, padding=True).to(device)
    with torch.no_grad():
        logits = model(**inputs).logits  # (batch, seq, vocab)
    attn = inputs["attention_mask"].unsqueeze(-1).float()
    vecs = torch.max(torch.log1p(torch.relu(logits)) * attn, dim=1).values
    return vecs.cpu().numpy()


def main():
    if not SENTENCES_FILE.exists():
        print(f"오류: {SENTENCES_FILE} 없음. extract_114.py 먼저 실행하세요.")
        return

    # 문장 로드 ("파일명\t문장" 형식)
    filenames, sentences = [], []
    with open(SENTENCES_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if "\t" in line:
                fname, text = line.split("\t", 1)
                filenames.append(fname)
                sentences.append(text)
            else:
                filenames.append("")
                sentences.append(line)

    print(f"문장 수: {len(sentences):,}개")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"모델 로드: {MODEL_NAME} (device={device})")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = AutoModelForMaskedLM.from_pretrained(MODEL_NAME).to(device).eval()
    vocab_size = model.config.vocab_size

    # 희소 행렬 누적
    all_rows, all_cols, all_data = [], [], []
    total = len(sentences)

    for i in tqdm(range(0, total, BATCH_SIZE), desc="SPLADE 인코딩"):
        batch = sentences[i:i + BATCH_SIZE]
        vecs = encode_splade(batch, tokenizer, model, device)  # (batch, vocab)
        for j, vec in enumerate(vecs):
            nonzero = np.where(vec > 0)[0]
            if len(nonzero) == 0:
                continue
            all_rows.extend([i + j] * len(nonzero))
            all_cols.extend(nonzero.tolist())
            all_data.extend(vec[nonzero].tolist())

    print("희소 행렬 생성 중...")
    matrix = sp.csr_matrix(
        (all_data, (all_rows, all_cols)),
        shape=(total, vocab_size),
        dtype=np.float32,
    )

    # L2 정규화 (코사인 유사도 대응)
    norms = np.sqrt(matrix.power(2).sum(axis=1)).A1
    norms[norms == 0] = 1.0
    matrix = matrix.multiply(1.0 / norms[:, np.newaxis]).tocsr()

    SPLADE_DIR.mkdir(parents=True, exist_ok=True)
    sp.save_npz(str(MATRIX_FILE), matrix)
    print(f"행렬 저장: {MATRIX_FILE} (shape={matrix.shape}, nnz={matrix.nnz:,})")

    # 문장+파일명 저장
    with open(SENTENCES_OUT, "w", encoding="utf-8") as f:
        for fname, sent in zip(filenames, sentences):
            f.write(f"{fname}\t{sent}\n")
    print(f"문장 저장: {SENTENCES_OUT}")
    print(f"\n완료: {total:,}개 처리")


if __name__ == "__main__":
    main()
