from pathlib import Path

from openclaw_dify_expert_agent.application.services.blueprint_registry import (
    BlueprintRegistryService,
)


def test_blueprint_registry_loads_default_blueprints() -> None:
    blueprint_file = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "openclaw_dify_expert_agent"
        / "infrastructure"
        / "expert"
        / "default_blueprints.json"
    )

    items = BlueprintRegistryService(blueprint_file).list_blueprints()

    blueprint_ids = {item.blueprint_id for item in items}
    assert "minimal-chat-zh" in blueprint_ids
    assert "complex-capability-zh" in blueprint_ids
