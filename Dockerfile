FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/birge

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 birge \
    && useradd --uid 10001 --gid birge --no-create-home birge \
    && install -d -o birge -g birge uploads uploads/lost_items

COPY app app
COPY migrations migrations
COPY frontend frontend
COPY static static
COPY alembic.ini .
COPY scripts/create_admin.py scripts/create_admin.py
COPY scripts/cleanup_legacy.py scripts/cleanup_legacy.py
COPY scripts/process_academic_notifications.py scripts/process_academic_notifications.py
COPY scripts/run_academic_jobs.py scripts/run_academic_jobs.py

USER birge
EXPOSE 8000
CMD ["sh", "-c", "python -c 'from app.security import settings; settings()' && alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
