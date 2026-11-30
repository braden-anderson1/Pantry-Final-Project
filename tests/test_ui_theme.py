"""The design is light-only: a browser/OS in dark mode must not switch
Gradio's text to near-white on the light cards (it was unreadable)."""
from pantry.ui import CSS, HEAD


def test_page_always_uses_light_theme():
    assert "classList.remove('dark')" in HEAD
    assert "MutationObserver" in HEAD          # Gradio adds it after load
    assert 'name="color-scheme" content="light"' in HEAD
    assert ":root { color-scheme: light; }" in CSS
