import logging

from pydantic import ValidationError

from app.core.model_registry import ModelConfig
from app.schemas.routing_config_schema import (
    RoutingConfig,
    RoutingConfigUpdate,
)
from app.services.model_service import model_service
from app.services.provider_service import provider_service


logger = logging.getLogger(__name__)


class NoEligibleProviderError(ValueError):
    def __init__(
        self,
        complexity: str,
        required_tier: int,
        checked_models: list[dict[str, str | int | None]],
    ) -> None:
        self.complexity = complexity
        self.required_tier = required_tier
        self.checked_models = checked_models
        details = "; ".join(
            f"{item['provider']}/{item['model']}: {item['error_message']}"
            for item in checked_models
        ) or "No enabled model meets the required tier."
        super().__init__(
            f"No available provider for complexity '{complexity}' "
            f"(required tier {required_tier}). Checked: {details}"
        )


class RouterService:

    def __init__(self) -> None:
        self._routing_config = RoutingConfig()

    def get_routing_config(self) -> RoutingConfig:
        return self._routing_config

    def update_routing_config(
        self,
        updates: RoutingConfigUpdate,
    ) -> RoutingConfig:
        values = {
            **self._routing_config.model_dump(),
            **updates.model_dump(exclude_unset=True),
        }

        try:
            updated_config = RoutingConfig.model_validate(values)
        except ValidationError as exc:
            raise ValueError(
                f"Invalid routing configuration: {exc}"
            ) from exc

        self._routing_config = updated_config
        return self._routing_config

    def get_user_routing_config(
        self,
        db=None,
        user_id: int | None = None,
    ) -> RoutingConfig:
        if db is not None and user_id is not None:
            from app.models.database_models import UserRoutingConfig

            row = (
                db.query(UserRoutingConfig)
                .filter(UserRoutingConfig.user_id == user_id)
                .first()
            )
            if row:
                return RoutingConfig(
                    simple_min_tier=row.simple_min_tier,
                    moderate_min_tier=row.moderate_min_tier,
                    complex_min_tier=row.complex_min_tier,
                    quality_threshold=row.quality_threshold,
                    enable_escalation=row.enable_escalation,
                )
        return self._routing_config

    def update_user_routing_config(
        self,
        updates: RoutingConfigUpdate,
        db=None,
        user_id: int | None = None,
    ) -> RoutingConfig:
        if db is not None and user_id is not None:
            from app.models.database_models import UserRoutingConfig

            row = (
                db.query(UserRoutingConfig)
                .filter(UserRoutingConfig.user_id == user_id)
                .first()
            )
            current_vals = (
                {
                    "simple_min_tier": row.simple_min_tier,
                    "moderate_min_tier": row.moderate_min_tier,
                    "complex_min_tier": row.complex_min_tier,
                    "quality_threshold": row.quality_threshold,
                    "enable_escalation": row.enable_escalation,
                }
                if row
                else self._routing_config.model_dump()
            )
            merged = {**current_vals, **updates.model_dump(exclude_unset=True)}
            try:
                validated = RoutingConfig.model_validate(merged)
            except ValidationError as exc:
                raise ValueError(
                    f"Invalid routing configuration: {exc}"
                ) from exc

            if row:
                row.simple_min_tier = validated.simple_min_tier
                row.moderate_min_tier = validated.moderate_min_tier
                row.complex_min_tier = validated.complex_min_tier
                row.quality_threshold = validated.quality_threshold
                row.enable_escalation = validated.enable_escalation
            else:
                row = UserRoutingConfig(
                    user_id=user_id,
                    simple_min_tier=validated.simple_min_tier,
                    moderate_min_tier=validated.moderate_min_tier,
                    complex_min_tier=validated.complex_min_tier,
                    quality_threshold=validated.quality_threshold,
                    enable_escalation=validated.enable_escalation,
                )
                db.add(row)
            db.commit()
            db.refresh(row)
            return validated

        return self.update_routing_config(updates)

    def get_minimum_tier(
        self,
        complexity: str,
        config: RoutingConfig | None = None,
    ) -> int:
        cfg = config or self._routing_config
        return {
            "simple": cfg.simple_min_tier,
            "moderate": cfg.moderate_min_tier,
            "complex": cfg.complex_min_tier,
        }.get(complexity.lower(), cfg.simple_min_tier)

    def select_model(
        self,
        complexity: str,
        config: RoutingConfig | None = None,
    ) -> ModelConfig:
        required_tier = self.get_minimum_tier(complexity, config=config)

        eligible_models = [
            model
            for model in model_service.get_enabled_models()
            if model.quality_tier >= required_tier
        ]

        if not eligible_models:
            raise ValueError(
                f"No eligible model found for complexity: {complexity}"
            )

        selected_model = min(
            eligible_models,
            key=lambda model: (
                model.quality_tier,
                model.priority,
                model.input_cost_per_1k_tokens
                + model.output_cost_per_1k_tokens,
                model.average_latency_ms,
            ),
        )

        return selected_model

    def get_fallback_models(
        self,
        complexity: str,
        failed_provider: str,
        config: RoutingConfig | None = None,
    ) -> list[ModelConfig]:

        required_tier = self.get_minimum_tier(complexity, config=config)

        models = [
            model
            for model in model_service.get_enabled_models()
            if (
                model.provider != failed_provider
                and model.quality_tier >= required_tier
            )
        ]

        models.sort(
            key=lambda model: (
                model.quality_tier,
                model.priority,
                model.input_cost_per_1k_tokens
                + model.output_cost_per_1k_tokens,
                model.average_latency_ms,
            )
        )

        return models

    def get_routing_decision(
        self,
        complexity: str,
        confidence: float,
        config: RoutingConfig | None = None,
        credentials_map: dict | None = None,
    ) -> dict:
        routing_cfg = config or self._routing_config
        required_tier = self.get_minimum_tier(complexity, config=routing_cfg)
        tier_eligible_models = [
            model
            for model in model_service.get_enabled_models()
            if model.quality_tier >= required_tier
        ]

        logger.info(
            "[Router] complexity=%s required_tier=%s",
            complexity,
            required_tier,
        )
        logger.info(
            "[Router] eligible_models=%s",
            [
                f"{model.provider}/{model.model_id}"
                for model in tier_eligible_models
            ],
        )

        available_models = []
        checked_models: list[dict[str, str | int | None]] = []
        for model in tier_eligible_models:
            creds = credentials_map.get(model.provider) if credentials_map is not None else None
            if creds is not None and creds.source == "user":
                available, reason = provider_service.check_availability(
                    model.provider,
                    model.model_id,
                    credentials=creds,
                )
            else:
                available, reason = provider_service.check_availability(
                    model.provider,
                    model.model_id,
                )
            logger.info(
                "[ProviderCheck] %s / %s -> %s%s",
                model.provider,
                model.model_id,
                "available" if available else "unavailable",
                f": {reason}" if reason else "",
            )
            if available:
                available_models.append(model)
            else:
                checked_models.append(
                    {
                        "provider": model.provider,
                        "model": model.model_id,
                        "quality_tier": model.quality_tier,
                        "status": "unavailable",
                        "error_type": None,
                        "error_message": reason,
                    }
                )

        if not available_models:
            raise NoEligibleProviderError(
                complexity,
                required_tier,
                checked_models,
            )

        selected_model = min(
            available_models,
            key=lambda model: (
                model.quality_tier,
                model.priority,
                model.input_cost_per_1k_tokens
                + model.output_cost_per_1k_tokens,
                model.average_latency_ms,
            ),
        )
        logger.info(
            "[Router] selected=%s/%s",
            selected_model.provider,
            selected_model.model_id,
        )

        return {
            "complexity": complexity,
            "confidence": confidence,
            "required_tier": required_tier,
            "selected_provider": selected_model.provider,
            "selected_model": selected_model.model_id,
            "quality_tier": selected_model.quality_tier,
            "available_models": available_models,
            "reason": (
                f"Selected {selected_model.model_id} "
                f"from {selected_model.provider} "
                f"for {complexity} complexity."
            ),
        }


router_service = RouterService()