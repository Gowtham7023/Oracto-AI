from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.routes import router
from app.api.evaluation import router as evaluation_router
from app.api.api_keys import router as api_keys_router
from app.api.conversations import router as conversations_router
from app.database.database import get_db
from app.dependencies.auth import get_current_active_user, get_current_user
from app.models.auth_models import User
from app.models.database_models import Base
from app.schemas.routing_config_schema import RoutingConfigUpdate
from app.services.resilience_service import circuit_breaker
from app.services.router_service import router_service


@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    with Session(engine) as s:
        user = User(
            id=1,
            email="test@example.com",
            hashed_password="some_hashed_password",
            full_name="Default Test User",
            is_active=True,
        )
        s.add(user)
        s.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def app(test_engine):
    application = FastAPI()
    application.include_router(router, prefix="/api/v1")
    application.include_router(evaluation_router, prefix="/api/v1")
    application.include_router(api_keys_router, prefix="/api/v1")
    application.include_router(conversations_router, prefix="/api/v1")

    def override_get_db() -> Iterator[Session]:
        with Session(test_engine) as session:
            yield session

    default_user = User(
        id=1,
        email="test@example.com",
        hashed_password="some_hashed_password",
        full_name="Default Test User",
        is_active=True,
    )

    application.dependency_overrides[get_db] = override_get_db
    application.dependency_overrides[get_current_user] = lambda: default_user
    application.dependency_overrides[get_current_active_user] = lambda: default_user
    return application


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def reset_routing_config():
    router_service.update_routing_config(
        RoutingConfigUpdate.model_validate(
            {
                "simple_min_tier": 1,
                "moderate_min_tier": 2,
                "complex_min_tier": 3,
                "quality_threshold": 0.70,
                "enable_escalation": True,
            }
        )
    )
    yield
    router_service.update_routing_config(
        RoutingConfigUpdate.model_validate(
            {
                "simple_min_tier": 1,
                "moderate_min_tier": 2,
                "complex_min_tier": 3,
                "quality_threshold": 0.70,
                "enable_escalation": True,
            }
        )
    )


@pytest.fixture(autouse=True)
def reset_circuit_breaker():
    circuit_breaker.reset()
    yield
    circuit_breaker.reset()


@pytest.fixture(autouse=True)
def mock_provider_availability(monkeypatch):
    monkeypatch.setattr(
        "app.services.router_service.provider_service.check_availability",
        lambda provider, model, credentials=None: (True, "Available in test."),
    )
