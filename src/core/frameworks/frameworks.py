"""
Framework Registry — defines patterns for detecting automation selectors
across all major test frameworks: Playwright, Selenium, Cypress,
WebdriverIO, Robot Framework, Puppeteer, TestCafe, Capybara.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Pattern
import re


@dataclass
class FrameworkPattern:
    """Regex pattern for a specific method call in a test framework."""
    framework: str          # e.g. "playwright", "selenium"
    method: str             # e.g. "locator", "find_element"
    pattern: Pattern        # compiled regex to extract the selector value
    selector_type: str      # "css", "xpath", "id", "name", "text", "auto"


# ---------------------------------------------------------------------------
# Pattern library — each tuple is (framework, method, regex, selector_type)
# The regex MUST have a named group `selector` capturing the raw value.
# ---------------------------------------------------------------------------

FRAMEWORK_PATTERNS: list[FrameworkPattern] = [

    # ── Playwright (Python / JS / TS) ──────────────────────────────────────
    FrameworkPattern("playwright", "locator",
        re.compile(r'\.locator\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "auto"),
    FrameworkPattern("playwright", "fill",
        re.compile(r'\.fill\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "auto"),
    FrameworkPattern("playwright", "click",
        re.compile(r'\.click\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "auto"),
    FrameworkPattern("playwright", "waitForSelector",
        re.compile(r'\.waitForSelector\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "auto"),
    FrameworkPattern("playwright", "getByTestId",
        re.compile(r'\.getByTestId\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "testid"),
    FrameworkPattern("playwright", "getByRole",
        re.compile(r'\.getByRole\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "role"),
    FrameworkPattern("playwright", "getByText",
        re.compile(r'\.getByText\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "text"),
    FrameworkPattern("playwright", "getByLabel",
        re.compile(r'\.getByLabel\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "label"),
    FrameworkPattern("playwright", "getByPlaceholder",
        re.compile(r'\.getByPlaceholder\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "placeholder"),

    # ── Selenium (Python) ──────────────────────────────────────────────────
    FrameworkPattern("selenium_py", "find_element CSS",
        re.compile(r'find_element\([^,]*CSS_SELECTOR[^,]*,\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),
    FrameworkPattern("selenium_py", "find_element XPATH",
        re.compile(r'find_element\([^,]*XPATH[^,]*,\s*["\'](?P<selector>[^"\']+)["\']'),
        "xpath"),
    FrameworkPattern("selenium_py", "find_element ID",
        re.compile(r'find_element\([^,]*\bID\b[^,]*,\s*["\'](?P<selector>[^"\']+)["\']'),
        "id"),
    FrameworkPattern("selenium_py", "find_element NAME",
        re.compile(r'find_element\([^,]*\bNAME\b[^,]*,\s*["\'](?P<selector>[^"\']+)["\']'),
        "name"),
    FrameworkPattern("selenium_py", "find_elements CSS",
        re.compile(r'find_elements\([^,]*CSS_SELECTOR[^,]*,\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),

    # ── Selenium (Java) ────────────────────────────────────────────────────
    FrameworkPattern("selenium_java", "By.cssSelector",
        re.compile(r'By\.cssSelector\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),
    FrameworkPattern("selenium_java", "By.xpath",
        re.compile(r'By\.xpath\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "xpath"),
    FrameworkPattern("selenium_java", "By.id",
        re.compile(r'By\.id\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "id"),
    FrameworkPattern("selenium_java", "By.name",
        re.compile(r'By\.name\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "name"),
    FrameworkPattern("selenium_java", "By.className",
        re.compile(r'By\.className\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "class"),

    # ── Cypress ────────────────────────────────────────────────────────────
    FrameworkPattern("cypress", "cy.get",
        re.compile(r'cy\.get\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),
    FrameworkPattern("cypress", "cy.contains",
        re.compile(r'cy\.contains\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "text"),
    FrameworkPattern("cypress", "cy.find",
        re.compile(r'\.find\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),

    # ── WebdriverIO ────────────────────────────────────────────────────────
    FrameworkPattern("webdriverio", "$",
        re.compile(r'(?<!\w)\$\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "auto"),
    FrameworkPattern("webdriverio", "$$",
        re.compile(r'\$\$\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "auto"),
    FrameworkPattern("webdriverio", "browser.$",
        re.compile(r'browser\.\$\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "auto"),

    # ── Puppeteer ──────────────────────────────────────────────────────────
    FrameworkPattern("puppeteer", "page.$",
        re.compile(r'page\.\$\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),
    FrameworkPattern("puppeteer", "page.$$",
        re.compile(r'page\.\$\$\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),
    FrameworkPattern("puppeteer", "page.waitForSelector",
        re.compile(r'page\.waitForSelector\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),
    FrameworkPattern("puppeteer", "page.click",
        re.compile(r'page\.click\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),

    # ── TestCafe ───────────────────────────────────────────────────────────
    FrameworkPattern("testcafe", "Selector",
        re.compile(r'Selector\(\s*["\'](?P<selector>[^"\']+)["\']'),
        "css"),

    # ── Robot Framework (SeleniumLibrary keywords) ─────────────────────────
    FrameworkPattern("robot", "Click Element",
        re.compile(r'Click Element\s+(?P<selector>\S+)'),
        "auto"),
    FrameworkPattern("robot", "Input Text",
        re.compile(r'Input Text\s+(?P<selector>\S+)'),
        "auto"),
    FrameworkPattern("robot", "Page Should Contain Element",
        re.compile(r'Page Should Contain Element\s+(?P<selector>\S+)'),
        "auto"),
]
