"""UI 冒烟的 Playwright 夹具（不依赖 pytest-playwright 插件）。"""

import pytest

pytest.importorskip("playwright", reason="未安装 playwright，跳过 UI 冒烟")


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as exc:  # 没装浏览器时跳过，而不是让全量执行变红
            pytest.skip(f"未安装 Chromium，先执行 python -m playwright install chromium（{exc}）")
        yield b
        b.close()


@pytest.fixture()
def page(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    yield pg
    ctx.close()
