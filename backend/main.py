import json
import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from backend.schemas import (
    ForecastResponse,
    HealthResponse,
    ModelCardResponse,
    ScenarioResponse,
)
from backend.stubs import (
    ArtifactError,
    get_forecast,
    get_model_card,
    get_scenario,
)

app = FastAPI(title="OpenAg Risk Twin", version="0.1.0")

ALLOWED_ORIGIN_REGEX = os.getenv(
    "ALLOWED_ORIGIN_REGEX",
    r"https://.*\.vercel\.app|http://(localhost|127\.0\.0\.1):3000",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=ALLOWED_ORIGIN_REGEX,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _serve(loader, artifact: str):
    """Load a committed artifact and fail closed with 503 if it is missing or invalid."""
    try:
        return loader()
    except ArtifactError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (json.JSONDecodeError, ValidationError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=503,
            detail=f"{artifact} failed contract validation: {exc}",
        ) from exc


@app.get("/")
def root():
    return {"service": "openag-risk-twin", "docs": "/docs", "status": "/status"}


@app.get("/status", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get("/forecast", response_model=ForecastResponse)
def forecast() -> ForecastResponse:
    return _serve(get_forecast, "forecast.json")


@app.get("/scenario", response_model=ScenarioResponse)
def scenario() -> ScenarioResponse:
    return _serve(get_scenario, "scenario")


@app.get("/model-card", response_model=ModelCardResponse)
def model_card() -> ModelCardResponse:
    return _serve(get_model_card, "model_card.json")
