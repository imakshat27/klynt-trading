from celery import Celery

from backend.core.config import settings

app = Celery("klynt", broker=settings.celery_broker_url)
app.conf.update(
    broker_connection_retry_on_startup=True,
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
)
