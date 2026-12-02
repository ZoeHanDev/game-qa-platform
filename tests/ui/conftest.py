"""UI 冒烟的 Playwright 夹具（不依赖 pytest-playwright 插件）。"""

import pytest

pytest.importorskip("playwright", reason="未安装 playwright，跳过 UI 冒烟")


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


@pytest.fixture()
def page(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    yield pg
    ctx.close()
