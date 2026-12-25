from pathlib import Path
from playwright.sync_api import sync_playwright

html_path = Path("test_form.html").resolve().as_uri()

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    page = browser.new_page()

    page.goto(html_path)

    page.locator("#name").fill("Ranjith Vemula")
    page.locator("#email").fill("test@example.com")
    page.locator("#position").fill("ServiceNow Analyst")

    print("Name:", page.locator("#name").input_value())
    print("Email:", page.locator("#email").input_value())
    print("Position:", page.locator("#position").input_value())

    page.locator("#submit").click()

    print("Result:", page.locator("#result").inner_text())

    input("Press ENTER to close...")
    browser.close()