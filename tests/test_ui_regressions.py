"""Runtime QA regressions; service responses are explicit test fixtures."""
import pytest

from pantry.ui import build_ui, empty_editor


def callback(app, name):
    return next(f for f in app.fns.values() if f.name == name)


def component(app, label):
    return next(c for c in app.blocks.values() if getattr(c, 'label', None) == label)


def test_inventory_actions_use_the_visible_editor(db):
    app = build_ui(None, db)
    editor = component(app, 'Your List — Edit, Add or Delete Before Saving')
    for name in ['do_scan', 'do_add_row', 'do_remove_selected', 'do_confirm']:
        assert editor in callback(app, name).inputs
        assert editor in callback(app, name).outputs
    added = callback(app, 'do_add_row').fn(empty_editor())
    assert len(added) == 1
    added.loc[0] = ['rice', 100, 'g', 5, 'pantry']
    result = callback(app, 'do_confirm').fn(added)
    assert result[0].empty
    assert db.list_items()[0]['name'] == 'rice'
    assert callback(app, 'do_confirm').fn(result[0])[1].startswith('⚠️ Nothing to save')


def test_saved_targets_populate_controls_and_reload(db):
    db.set_targets({'mode': 'per_meal', 'values': {'energy_kcal': 500, 'protein_g': 30},
                    'tolerance_pct': 15})
    app = build_ui(None, db)
    assert component(app, 'Target Mode').value == 'Per Meal'
    assert component(app, 'Calories').value == 500
    assert component(app, 'Protein (g)').value == 30
    assert component(app, 'Tolerance (%)').value == 15
    db.set_targets({'mode': 'daily', 'values': {'energy_kcal': 2000}, 'tolerance_pct': 20})
    refreshed = callback(app, 'refresh_target_controls').fn()
    assert refreshed == ('Daily', 2000, 0, 0, 0, 20)


@pytest.mark.parametrize('remove', [False, True])
def test_revisions_keep_saved_constraints(db, monkeypatch, remove):
    from types import SimpleNamespace
    from pantry.verify import VerifyReport, CheckResult
    db.add_items([{'name': 'rice', 'quantity': 100, 'unit': 'g'}])
    db.set_targets({'mode': 'per_meal', 'values': {'energy_kcal': 500}})
    db.set_budget(1)
    app = build_ui(SimpleNamespace(kroger=SimpleNamespace(zip_code=None)), db)
    recipe = {'title': 'Rice', 'servings': 1, 'ingredients': [{'name': 'rice', 'quantity_g': 100}],
              'instructions': ['Boil rice.']}
    received = {}
    def revise(clients, database, old, instruction, **kwargs):
        received.update(kwargs)
        report = VerifyReport(True, {k: CheckResult('ok') for k in ['inventory', 'macros', 'price']},
                              [], 1, {}, 1, [])
        return recipe, [report]
    monkeypatch.setattr('pantry.ui.revise_recipe', revise)
    # Swap/Remove read the per-session recipe from gr.State (last input)
    inputs_n = 2 if remove else 3
    fn = next(f for f in app.fns.values() if f.name == '<lambda>' and len(f.inputs) == inputs_n
              and getattr(f.inputs[0], 'label', '') == 'Recipe Ingredient')
    out = fn.fn('rice', recipe) if remove else fn.fn('rice', 'rice', recipe)
    assert out[-1] == recipe  # revised recipe goes back into the session state
    assert received['macro_targets'] == db.get_targets()
    assert received['budget'] == db.get_budget()


def test_saved_selector_refreshes_choices_after_create_delete(db):
    app = build_ui(None, db)
    db.save_plan([{'title': 'Rice'}], name='New plan')
    update = callback(app, 'do_refresh').fn()
    assert isinstance(update, dict) and update['__type__'] == 'update'
    assert len(update['choices']) == 1
    assert 'New plan' in update['choices'][0]
    plan_label = update['choices'][0]
    update, message = callback(app, 'do_delete').fn(plan_label)
    assert update['choices'] == [] and update['value'] is None
    assert 'Deleted' in message
    plan_fn = callback(app, 'do_plan')
    deps = app.get_config_file()['dependencies']
    plan_dep = next(d for d in deps if d['id'] == plan_fn._id)
    assert any(d['trigger_after'] == plan_dep['id'] and d['outputs'] ==
               [component(app, 'Saved Plans')._id] for d in deps)


def test_saved_plan_shows_instructions_and_persisted_report(tmp_path):
    from dataclasses import asdict
    from pantry.db import PantryDB
    from pantry.verify import VerifyReport, CheckResult
    path = tmp_path / 'plans.db'
    db = PantryDB(path)
    recipe = {'title': 'Rice', 'servings': 1,
              'ingredients': [{'name': 'rice', 'quantity_g': 100}],
              'instructions': ['Boil rice until cooked.']}
    report = VerifyReport(True, {k: CheckResult('ok') for k in ['inventory', 'macros', 'price']},
                          [], 1, {'per_serving': {'energy_kcal': 130}}, 2, ['QA fixture'])
    pid = db.save_plan([recipe], reports=[asdict(report)])
    reopened = PantryDB(path)
    assert reopened.get_plan(pid)['reports'][0]['cost_total'] == 2
    app = build_ui(None, reopened)
    label = callback(app, 'do_refresh').fn()['choices'][0]
    text = callback(app, 'do_view').fn(label)
    assert 'Boil rice until cooked.' in text
    assert 'VERIFIED' in text and '$2.00' in text
    assert 'snapshot' in text.lower()


def test_legacy_saved_plan_shows_instructions_without_claiming_verified(db):
    recipe = {'title': 'Old rice', 'servings': 1, 'ingredients': [],
              'instructions': ['Boil rice.']}
    db.save_plan([recipe])
    app = build_ui(None, db)
    label = callback(app, 'do_refresh').fn()['choices'][0]
    text = callback(app, 'do_view').fn(label)
    assert 'Boil rice.' in text
    assert 'No verification snapshot' in text


def test_generated_plan_persists_verification_snapshot(db, monkeypatch):
    from types import SimpleNamespace
    from pantry.verify import VerifyReport, CheckResult
    db.add_items([{'name': 'rice', 'quantity': 100, 'unit': 'g'}])
    recipe = {'title': 'Rice', 'servings': 1, 'ingredients': [], 'instructions': ['Cook rice.']}
    report = VerifyReport(False, {'inventory': CheckResult('ok'),
                                 'macros': CheckResult('unavailable'), 'price': CheckResult('unavailable')},
                          ['Service not configured'], 1, {}, None, [])
    monkeypatch.setattr('pantry.cook.generate_recipe', lambda *a, **kw: (recipe, [report]))
    app = build_ui(SimpleNamespace(kroger=SimpleNamespace(zip_code=None)), db)
    callback(app, 'do_plan').fn(1, 0, False)
    saved = db.list_plans()[0]
    assert saved['reports'][0]['passed'] is False
    assert saved['reports'][0]['errors'] == ['Service not configured']
