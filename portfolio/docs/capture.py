"""Optional local screenshot and browser smoke test. Requires Edge and Playwright."""

import socket
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from backend.demo import app

with socket.socket() as sock, TemporaryDirectory() as temp, sync_playwright() as pw:
    sock.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    browser = pw.chromium.launch(channel="msedge", headless=True)
    size = dict(width=1366, height=890)
    context = browser.new_context(
        viewport=size, record_video_dir=temp, record_video_size=size, locale="es-MX", timezone_id="UTC", color_scheme="light"
    )
    context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
    page = context.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(origin)
    page.locator(".day-row").first.wait_for()
    page.locator(".case-link").first.wait_for()

    def capture(name):
        page.wait_for_timeout(600)
        page.screenshot(path=root / "docs" / (name + ".png"))
        page.wait_for_timeout(1900)

    capture("dashboard")
    page.locator(".learning > summary").click()
    page.locator(".learning input").check()
    capture("outcomes")
    page.locator(".learning > summary").click()
    page.locator(".day-row").first.click()
    page.wait_for_timeout(2300)
    page.get_by_role("button", name="Brechas", exact=True).click()
    page.get_by_text("Simular esta mejora", exact=True).click()
    capture("skills")
    page.get_by_role("button", name="Hoy", exact=True).click()
    page.locator(".case-link").first.click()
    page.locator(".practice-toggle").click()
    page.get_by_text("Preguntas en inglés").click()
    page.locator(".practice-toggle").evaluate("e=>e.scrollIntoView({block:'start'})")
    page.get_by_text("Comparar con la guía").click()
    capture("interview")
    page.locator(".practice-toggle").click()
    page.locator(".editor form select").select_option("offer")
    page.get_by_text("Guardar actualización").click()
    page.get_by_role("status").first.wait_for()
    assert page.request.get(origin + "/api/learning").json()["overall"]["offers"] == 3
    page.get_by_role("button", name="Hoy", exact=True).click()
    page.locator(".day-row").first.wait_for()
    page.wait_for_timeout(1500)
    video = page.video
    context.close()
    video.save_as(root / "docs" / "walkthrough.webm")
    mobile = browser.new_page(viewport={"width": 375, "height": 812})
    mobile.goto(origin)
    mobile.locator(".day-row").first.wait_for(timeout=5000)
    assert mobile.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    browser.close()
    server.should_exit = True
    thread.join(timeout=3)
    print("Desktop walkthrough and mobile width checks passed")
