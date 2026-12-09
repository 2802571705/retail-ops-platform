"""Playwright 浏览器、测试账号及失败截图夹具。"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Page, sync_playwright


@pytest.fixture(scope="session")
def ui_context() -> dict:
    path = Path(os.environ["RETAILOPS_UI_CONTEXT"])
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def browser() -> Browser:
    headless = os.getenv("RETAILOPS_UI_HEADLESS", "1") != "0"
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(headless=headless)
        yield instance
        instance.close()


@pytest.fixture
def page(browser: Browser, request: pytest.FixtureRequest) -> Page:
    context = browser.new_context(
        viewport={"width": 1440, "height": 1000},
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
    )
    current = context.new_page()
    page_errors: list[str] = []
    current.on("pageerror", lambda error: page_errors.append(str(error)))
    yield current

    evidence = Path(os.getenv("RETAILOPS_UI_EVIDENCE_DIR", "tests/results/qa_4c/evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    if page_errors:
        (evidence / f"{request.node.name}_page_errors.json").write_text(
            json.dumps(page_errors, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    current.close()
    context.close()
    if page_errors:
        raise AssertionError("浏览器出现未处理的 JavaScript 异常：" + "；".join(page_errors))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or not report.failed:
        return
    current = item.funcargs.get("page")
    if current is None:
        return
    evidence = Path(os.getenv("RETAILOPS_UI_EVIDENCE_DIR", "tests/results/qa_4c/evidence"))
    evidence.mkdir(parents=True, exist_ok=True)
    current.screenshot(path=str(evidence / f"{item.name}_failed.png"), full_page=True)
