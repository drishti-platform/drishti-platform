# Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
# Drishti platform. Proprietary: see LICENSE.
"""The consumer's two pages in Chromium: the grid, form and chart draw and work from the Elements release alone; <rachana-view> draws the
Sutra from the Rachana package alone. Any console error, failed request or policy violation fails. Run by `reuse/run.py --browser`."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from serve import serve


@pytest.fixture(scope="module")
def site():
    if "REUSE_ELEMENTS" not in os.environ:
        pytest.fail("run with python3 reuse/run.py --browser")
    server = serve(Path(os.environ["REUSE_ELEMENTS"]), Path(os.environ["REUSE_RACHANA"]))
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture()
def page(browser):
    page = browser.new_page(viewport={"width": 1200, "height": 900})
    trouble: list[str] = []
    page.on("console", lambda m: m.type == "error" and trouble.append(m.text))
    page.on("pageerror", lambda e: trouble.append(str(e)))
    page.on("response", lambda r: r.status >= 400 and not r.url.endswith("favicon.ico") and trouble.append(f"{r.status} {r.url}"))
    yield page
    page.close()
    assert not [t for t in trouble if "favicon" not in t], trouble


def test_the_blotter_draws_saves_a_trade_and_redraws_the_chart(site, page):
    page.goto(f"{site}/consumer/blotter.html")
    grid = page.locator("#grid")
    expect(grid).to_contain_text("T-1", timeout=30000)
    expect(page.locator("#chart canvas, #chart svg").first).to_be_visible()
    form = page.locator("#form")
    form.get_by_role("button", name="Save").click()
    expect(form.get_by_role("alert").first).to_contain_text("to fix")
    for label, value in (("Trade", "T-9"), ("Quantity", "1000"), ("Price", "2.5")):
        form.get_by_label(label, exact=True).fill(value)
    form.get_by_role("radiogroup", name="Desk").get_by_text("FX", exact=True).click()
    form.get_by_role("radiogroup", name="Side").get_by_text("Buy", exact=True).click()
    form.get_by_role("button", name="Save").click()
    expect(grid).to_contain_text("T-9")
    assert page.evaluate("window.consumer.rows.at(-1).notional") == 2500


def test_a_grid_cell_is_edited_with_the_keyboard(site, page):
    page.goto(f"{site}/consumer/blotter.html")
    cell = page.locator("#grid").get_by_text("250,000", exact=True)
    cell.dblclick(timeout=30000)
    page.keyboard.press("Control+A")
    page.keyboard.type("300000")
    page.keyboard.press("Enter")
    expect(page.locator("#grid")).to_contain_text("30,000,000")


def test_the_sutra_dashboard_paints_its_figures(site, page):
    page.goto(f"{site}/consumer/dashboard.html")
    page.wait_for_selector("body[data-ready='yes']", timeout=30000)
    expect(page.locator("#board")).to_contain_text("42,000,000")
    expect(page.locator("#board")).to_contain_text("Notional by desk")
