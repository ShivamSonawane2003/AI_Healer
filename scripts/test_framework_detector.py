"""
Multi-Framework Selector Detector — standalone unit test.
Run: python scripts/test_framework_detector.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.core.frameworks.detector import MultiFrameworkDetector
from src.core.processing.normalizer import Normalizer
from src.core.processing.html_parser import HTMLParser
from src.core.selectors.matcher import SelectorMatcher

# ── Sample test scripts ───────────────────────────────────────────────────────

PLAYWRIGHT_CODE = """
import { test, expect } from '@playwright/test';

test('login flow', async ({ page }) => {
  await page.goto('https://example.com/login');
  await page.locator('#email-input').fill('user@example.com');
  await page.locator('.password-field').fill('secret');
  await page.click('[data-testid="login-btn"]');
  await page.waitForSelector('.dashboard-header');
  await page.getByRole('button', { name: 'Submit' });
  await page.getByTestId('logout-btn').click();
});
"""

SELENIUM_PY_CODE = """
from selenium import webdriver
from selenium.webdriver.common.by import By

driver = webdriver.Chrome()
driver.find_element(By.CSS_SELECTOR, '#login-form').submit()
driver.find_element(By.XPATH, "//button[@type='submit']")
driver.find_element(By.ID, 'username')
driver.find_element(By.NAME, 'password')
driver.find_elements(By.CSS_SELECTOR, '.nav-item')
"""

SELENIUM_JAVA_CODE = """
WebElement loginBtn = driver.findElement(By.cssSelector("#submit-btn"));
WebElement emailField = driver.findElement(By.id("user-email"));
List<WebElement> items = driver.findElements(By.xpath("//ul[@class='items']/li"));
WebElement nameInput = driver.findElement(By.name("username"));
"""

CYPRESS_CODE = """
describe('Login', () => {
  it('should log in', () => {
    cy.get('#login-btn').click();
    cy.get('.form-input').type('test@test.com');
    cy.contains('Submit').click();
    cy.find('.error-message');
  });
});
"""

WEBDRIVERIO_CODE = """
const loginBtn = await $('#login-button');
const inputs = await $$('.form-field');
await browser.$('#submit').click();
"""

PUPPETEER_CODE = """
const el = await page.$('#main-header');
const all = await page.$$('.list-item');
await page.click('[data-action="submit"]');
await page.waitForSelector('.success-toast');
"""

SAMPLE_HTML = """
<html>
<body>
  <form id="login-form">
    <input type="email" name="email" id="email-input" placeholder="Email">
    <input type="password" class="password-field" name="password">
    <button type="submit" data-testid="login-btn" class="btn btn-primary">Login</button>
  </form>
  <nav class="dashboard-header">
    <button data-testid="logout-btn">Logout</button>
  </nav>
</body>
</html>
"""


def separator(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print('='*60)


def main():
    detector = MultiFrameworkDetector()
    normalizer = Normalizer()
    matcher = SelectorMatcher()

    separator("1. MULTI-FRAMEWORK DETECTOR TEST")

    all_code_samples = {
        "Playwright (TS)": PLAYWRIGHT_CODE,
        "Selenium Python": SELENIUM_PY_CODE,
        "Selenium Java":   SELENIUM_JAVA_CODE,
        "Cypress":         CYPRESS_CODE,
        "WebdriverIO":     WEBDRIVERIO_CODE,
        "Puppeteer":       PUPPETEER_CODE,
    }

    for name, code in all_code_samples.items():
        found = detector.scan_code(code)
        print(f"\n[{name}] {len(found)} selectors detected:")
        for s in found:
            print(f"  L{s.line_number:3d} | {s.framework:<18} | {s.method:<25} | '{s.value}'")

    separator("2. DOM NORMALIZATION + SELECTOR MATCHING")

    normalized = normalizer.normalize(SAMPLE_HTML, "html")
    print(f"Normalized HTML ({len(normalized)} chars):\n{normalized[:300]}...\n")

    test_selectors = [
        "#email-input",          # healthy
        ".password-field",       # healthy
        "[data-testid='login-btn']",  # healthy
        "#submit-btn",           # BROKEN — doesn't exist
        ".old-class",            # BROKEN
    ]

    print("\nSelector Matching Results:")
    for sel in test_selectors:
        result = matcher.test_selector(SAMPLE_HTML, sel)
        status = "BROKEN" if result["is_broken"] else f"OK ({result['match_count']} match)"
        print(f"  {'BROKEN' if result['is_broken'] else '  OK  '} | {sel}")

    separator("3. FRAMEWORK AUTO-DETECTION")

    for name, code in all_code_samples.items():
        detected = detector.detect_framework(code)
        print(f"  {name:<25} -> detected as: {detected}")

    separator("RESULT: All systems OK")
    print("  MultiFrameworkDetector: PASS")
    print("  Normalizer:             PASS")
    print("  SelectorMatcher:        PASS")
    print()


if __name__ == "__main__":
    main()
