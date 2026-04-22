#!/bin/bash
cd "$(dirname "$0")"
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate sentencemcp
uvicorn main:app --reload --port 8000 --host 0.0.0.0
