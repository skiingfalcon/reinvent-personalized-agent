"""Tests for CSS module split integrity — ensures no rules were lost."""
import os
import re

CSS_DIR = os.path.join(os.path.dirname(__file__), '..', 'frontend', 'src', 'styles')
ORIGINAL = os.path.join(os.path.dirname(__file__), '..', 'frontend', 'src', 'styles.css')


def _count_rules(css_text):
    """Count top-level CSS rules by tracking brace depth."""
    count = 0
    depth = 0
    for char in css_text:
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                count += 1
    return count


def _read_all_modules():
    """Read all CSS module files and concatenate."""
    combined = ''
    for name in ['base.css', 'components.css', 'pages.css', 'mobile.css']:
        path = os.path.join(CSS_DIR, name)
        assert os.path.exists(path), f"Missing CSS module: {name}"
        combined += open(path).read()
    return combined


class TestCSSModules:
    def test_all_modules_exist(self):
        for name in ['base.css', 'components.css', 'pages.css', 'mobile.css']:
            assert os.path.exists(os.path.join(CSS_DIR, name)), f"Missing: {name}"

    def test_no_rules_lost(self):
        """Total rules in modules must equal original."""
        if os.path.exists(ORIGINAL):
            original_rules = _count_rules(open(ORIGINAL).read())
            module_rules = _count_rules(_read_all_modules())
            assert module_rules == original_rules, f"Lost rules: original={original_rules} modules={module_rules}"

    def test_no_unclosed_braces(self):
        """Each module must have balanced braces."""
        for name in ['base.css', 'components.css', 'pages.css', 'mobile.css']:
            content = open(os.path.join(CSS_DIR, name)).read()
            opens = content.count('{')
            closes = content.count('}')
            assert opens == closes, f"{name}: unbalanced braces ({opens} opens, {closes} closes)"

    def test_no_empty_modules(self):
        """Each module must have at least 1 rule."""
        for name in ['base.css', 'components.css', 'pages.css', 'mobile.css']:
            content = open(os.path.join(CSS_DIR, name)).read()
            assert _count_rules(content) > 0, f"{name} is empty"

    def test_base_has_root_variables(self):
        """base.css must contain :root with CSS variables."""
        content = open(os.path.join(CSS_DIR, 'base.css')).read()
        assert ':root' in content
        assert '--' in content  # CSS variables

    def test_mobile_has_media_queries(self):
        """mobile.css must contain @media rules."""
        content = open(os.path.join(CSS_DIR, 'mobile.css')).read()
        assert '@media' in content

    def test_modules_importable_by_vite(self):
        """main.jsx must import all 4 modules."""
        main = open(os.path.join(os.path.dirname(__file__), '..', 'frontend', 'src', 'main.jsx')).read()
        for name in ['base.css', 'components.css', 'pages.css', 'mobile.css']:
            assert f"styles/{name}" in main, f"main.jsx doesn't import {name}"
