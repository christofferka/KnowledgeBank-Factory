from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import config
import github_client
import metrics
import storage
import worker

app = FastAPI(title="KnowledgeBank Runner")


class TaskIn(BaseModel):
    issue_number: int
    title: str
    specification: str
    feedback: str = ""


def _require_token(token: str | None) -> None:
    if not config.RUNNER_TOKEN:
        raise HTTPException(status_code=500, detail="RUNNER_TOKEN not configured")
    if token != config.RUNNER_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Runner-Token")


@app.get("/health")
def health():
    return {"status": "ok", "busy": worker.is_busy()}


@app.post("/tasks")
def post_task(task: TaskIn, x_runner_token: str | None = Header(default=None)):
    _require_token(x_runner_token)

    ok, reason = github_client.verify_issue(task.issue_number)
    if not ok:
        raise HTTPException(status_code=400, detail=reason)

    if not worker.try_start(task.model_dump()):
        raise HTTPException(status_code=409, detail="Runner busy or unacked results pending")

    return JSONResponse(status_code=202, content={"accepted": True, "issue_number": task.issue_number})


@app.get("/results")
def get_results(x_runner_token: str | None = Header(default=None)):
    _require_token(x_runner_token)
    return storage.get_all()


@app.post("/results/{result_id}/ack")
def ack_result(result_id: str, x_runner_token: str | None = Header(default=None)):
    _require_token(x_runner_token)
    if not storage.ack(result_id):
        raise HTTPException(status_code=404, detail="Result not found")
    return {"acknowledged": True}


@app.get("/metrics")
def get_metrics(x_runner_token: str | None = Header(default=None)):
    _require_token(x_runner_token)
    return metrics.summary()
