"""A/B Testing Experimentation Platform - FastAPI entrypoint.

Dashboard: /      Experiment detail: /experiment/{id}      API docs: /docs
"""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.routers import experiments, stats_tools

BASE = Path(__file__).resolve().parent

app = FastAPI(
    title="A/B Testing Experimentation Platform",
    description=(
        "Runs A/B tests end to end: experiment setup with a sample-size "
        "plan, user assignment, outcome collection, and statistically "
        "sound results with a don't-peek guardrail. Statistics engine "
        "validated on a real 588K-user marketing experiment."),
    version="1.0.0",
)

app.include_router(experiments.router)
app.include_router(stats_tools.router)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def page_home(request: Request):
    return templates.TemplateResponse(request, "index.html", {"active": "home"})


@app.get("/experiment/{exp_id}", response_class=HTMLResponse)
def page_experiment(request: Request, exp_id: int):
    return templates.TemplateResponse(
        request, "experiment.html", {"active": "home", "exp_id": exp_id})
