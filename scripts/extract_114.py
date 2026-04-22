"""
114 재난안전 수어 데이터셋에서 korean_text 추출
→ data/114/sentences.txt (줄당 "파일명\t문장", 중복 제거)
"""
import json
import os
from pathlib import Path
from multiprocessing import Pool, cpu_count
from tqdm import tqdm
import subprocess

SRC_DIR = Path("/raid/aihub/114_재난안전정보전달을위한수어영상데이터/data")
OUT_FILE = Path(__file__).parent.parent / "data" / "114" / "sentences.txt"
OUT_FILE.parent.mkdir(parents=True, exist_ok=True)


def extract_one(path: str) -> tuple[str, str]:
    """(파일명, 문장) 반환. 실패 시 ("", "") 반환"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        text = data.get("korean_text", "").strip()
        filename = Path(path).stem  # 확장자 제외 파일명
        return filename, text
    except Exception:
        return "", ""


def main():
    all_files = subprocess.check_output(
        ["find", str(SRC_DIR), "-name", "*.json"]
    ).decode().splitlines()
    total = len(all_files)
    print(f"총 {total:,}개 JSON 파일 발견")

    # 이미 추출된 파일이 있으면 기존 파일명 로드 후 이어서 진행
    seen_files = set()
    seen_texts = set()
    if OUT_FILE.exists():
        for line in OUT_FILE.read_text(encoding="utf-8").splitlines():
            if "\t" in line:
                fname, text = line.split("\t", 1)
                seen_files.add(fname)
                seen_texts.add(text)
        print(f"기존 파일 발견: {len(seen_files):,}줄 — 중복 스킵하며 이어서 진행")
    else:
        print("새로 시작")

    workers = min(cpu_count(), 16)
    print(f"병렬 처리: {workers}개 프로세스")

    count = len(seen_files)
    with open(OUT_FILE, "a", encoding="utf-8") as f, Pool(workers) as pool:
        for filename, text in tqdm(pool.imap_unordered(extract_one, all_files), total=total, desc="추출 중"):
            if filename and text and filename not in seen_files and text not in seen_texts:
                seen_files.add(filename)
                seen_texts.add(text)
                f.write(f"{filename}\t{text}\n")
                count += 1

    print(f"\n완료: 고유 문장 {count:,}개 → {OUT_FILE}")


if __name__ == "__main__":
    main()
