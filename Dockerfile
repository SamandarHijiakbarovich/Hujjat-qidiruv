FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/hf-cache \
    DATA_DIR=/data

# Tesseract — skanerlangan (matn qatlami yo'q) sahifalar uchun OCR,
# o'zbek lotin va kirill tillari bilan
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-uzb tesseract-ocr-uzb-cyrl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# PyTorch'ning faqat CPU versiyasi (CUDA'siz, image ancha kichik)
RUN pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install -r requirements.txt

# Modelni build vaqtida yuklab olamiz: konteyner ishga tushganda internet kerak emas
ARG EMBEDDING_MODEL=intfloat/multilingual-e5-base
ENV EMBEDDING_MODEL=${EMBEDDING_MODEL}
RUN python -c "import os; from sentence_transformers import SentenceTransformer as S; S(os.environ['EMBEDDING_MODEL'])"
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

COPY . .
RUN python manage.py collectstatic --noinput \
 && TESSDATA_DIR=$(dirname "$(find /usr/share/tesseract-ocr -name 'uzb.traineddata' | head -n1)") \
 && echo "export TESSDATA_PREFIX=$TESSDATA_DIR" > /etc/tessdata.env

EXPOSE 8000
VOLUME ["/data"]
CMD ["sh", "/app/docker/entrypoint.sh"]
