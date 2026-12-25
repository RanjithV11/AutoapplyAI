from playwright.sync_api import sync_playwright

with sync_playwright() as p:

    browser = p.chromium.launch(
        headless=False
    )

    page = browser.new_page()

    page.goto("https://example.com")

    print("Browser title:", page.title())
    print("Browser URL:", page.url)

    input("Press ENTER to close browser...")

    browser.close()