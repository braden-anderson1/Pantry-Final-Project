"""Verification requires affirmative success from inventory, USDA and Kroger."""
import pytest

from pantry.cook import format_report_markdown
from pantry.verify import verify_recipe
from test_verify import FakeKroger, FakeUSDA, INVENTORY, NoZipKroger, RECIPE, STAPLES


@pytest.mark.parametrize("usda,kroger,action", [
    (None, FakeKroger(), "USDA_API_KEY"),
    (FakeUSDA(missing_key=True), FakeKroger(), "USDA_API_KEY"),
    (FakeUSDA(), None, "KROGER_CLIENT_ID"),
    (FakeUSDA(), FakeKroger(missing_key=True), "KROGER_CLIENT_ID"),
    (FakeUSDA(), NoZipKroger(), "KROGER_ZIP_CODE"),
    (None, None, "USDA_API_KEY"),
])
def test_unavailable_checks_are_unverified_with_actionable_errors(usda, kroger, action):
    report = verify_recipe(
        RECIPE, inventory=INVENTORY, staples=STAPLES,
        usda_client=usda, kroger_client=kroger,
    )
    assert not report.passed
    assert report.summary().startswith("UNVERIFIED")
    assert any(action in error for error in report.errors)
    for check in report.checks.values():
        if check.status == "unavailable":
            assert check.detail
            assert all(detail in report.errors for detail in check.detail)
    rendered = format_report_markdown(report)
    assert "**UNVERIFIED**" in rendered
    assert "every check passed" not in rendered
    assert "**Unresolved errors**" in rendered


@pytest.mark.parametrize("operation", ["generate", "revise"])
@pytest.mark.parametrize("missing", ["usda", "kroger"])
def test_generation_does_not_retry_unavailable_prerequisites(operation, missing):
    from pantry.cook import generate_recipe, revise_recipe
    from test_cook import FakeDB, ScriptedClients, ScriptedQwen

    qwen = ScriptedQwen([RECIPE, RECIPE, RECIPE])
    clients = ScriptedClients(qwen)
    setattr(clients, missing, None)
    db = FakeDB([{"name": name} for name in INVENTORY])
    kwargs = {"attempts": 3, "macro_targets": {"energy_kcal": 75}}
    if operation == "generate":
        recipe, reports = generate_recipe(clients, db, **kwargs)
    else:
        recipe, reports = revise_recipe(clients, db, RECIPE, "Keep it mild", **kwargs)

    assert recipe == RECIPE
    assert not reports[-1].passed
    assert reports[-1].errors
    assert len(reports) == 1
    assert len(qwen.prompts) == 1  # recipe changes cannot supply credentials


def test_missing_kroger_credentials_with_selected_store_remains_unverified():
    report = verify_recipe(
        RECIPE, inventory=INVENTORY, staples=STAPLES,
        usda_client=FakeUSDA(), kroger_client=FakeKroger(missing_key=True),
        location_id="selected-store",
    )
    assert not report.passed
    assert report.checks["price"].status == "unavailable"
    assert any("KROGER_CLIENT_SECRET" in error for error in report.errors)
    assert report.cost_total is None
