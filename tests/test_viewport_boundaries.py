"""Synthetic production UI checks at tablet and responsive layout boundaries."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from test_after_school_browser import (
    assert_complete_forecast,
    browser_and_url,
    open_settings,
    open_weather_page,
    screenshot,
)


SIZES = [(1280, 800), (800, 1280)] + [
    (width, height) for height in (1280, 800) for width in (839, 840, 841, 569, 570, 571)
]


def layout_issues(page):
    """Inspect actual card contents, not just their outer grid rectangles."""
    return page.evaluate("""() => {
      // Measure the stable layout after intentional entrance/stamp animations.
      for (const animation of document.getAnimations()) {
        if (Number.isFinite(animation.effect?.getComputedTiming().iterations)) animation.finish();
      }
      const issues = [];
      const box = el => el.getBoundingClientRect();
      const contains = (outer, inner) => inner.left >= outer.left - 1 && inner.right <= outer.right + 1
        && inner.top >= outer.top - 1 && inner.bottom <= outer.bottom + 1;
      const overlaps = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
        && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
      const shell = document.querySelector('#dashboard-shell');
      const viewport = {left: 0, top: 0, right: innerWidth, bottom: innerHeight};
      const scrolls = /auto|scroll/.test(getComputedStyle(shell).overflowY);
      if (shell.scrollWidth > shell.clientWidth + 1) {
        const excess = [...shell.querySelectorAll('*')].filter(el => box(el).right > box(shell).right + 1);
        issues.push('shell horizontal overflow ' + JSON.stringify([shell.clientWidth, shell.scrollWidth,
          excess.slice(0, 8).map(el => [el.id || el.getAttribute('class') || el.tagName, box(el).right])]));
      }
      const progress = document.querySelector('.progress-band');
      if (progress.getClientRects().length) {
        const goal = progress.querySelector('.daycare-goal');
        const track = progress.querySelector('.track-area');
        for (const node of progress.querySelectorAll('.cheer-bubble, .progress-count-pill')) {
          if (!contains(box(track), box(node)) || overlaps(box(node), box(goal))) issues.push('progress text overlap');
        }
        if (box(track).width < 240) issues.push('progress track squeezed');
      }
      const sections = [...shell.children].filter(el => el.getClientRects().length && getComputedStyle(el).position !== 'absolute');
      for (let i = 0; i < sections.length; i++) {
        if (!scrolls && !contains(viewport, box(sections[i]))) issues.push(`${sections[i].className || sections[i].id}: outside viewport`);
        for (const next of sections.slice(i + 1)) {
          if (overlaps(box(sections[i]), box(next))) issues.push('shell sections overlap');
        }
      }
      for (const card of document.querySelectorAll('.step-card')) {
        const parts = [...card.children].filter(el => el.getClientRects().length && !el.classList.contains('stamp-overlay'));
        for (let i = 0; i < parts.length; i++) {
          if (!contains(box(card), box(parts[i]))) issues.push(`${card.dataset.stepId}: ${parts[i].className} outside card`);
          for (const next of parts.slice(i + 1)) {
            if (overlaps(box(parts[i]), box(next))) issues.push(`${card.dataset.stepId}: content overlaps`);
          }
        }
        const art = card.querySelector('.step-art');
        if (box(art).width < 44 || box(art).height < 44) issues.push(`${card.dataset.stepId}: art too small ${box(art).height}px, ${getComputedStyle(card).gridTemplateRows}`);
        if (!contains(box(card.querySelector('.step-art-wrap')), box(art))) issues.push(`${card.dataset.stepId}: art exceeds allocated row: ${JSON.stringify({art: box(art).toJSON(), row: box(card.querySelector('.step-art-wrap')).toJSON()})}`);
        if (card.classList.contains('is-done')) {
          const stamp = box(card.querySelector('.stamp-badge-inner'));
          for (const target of card.querySelectorAll('.step-title, .step-action-slot')) {
            if (overlaps(stamp, box(target))) issues.push(`${card.dataset.stepId}: stamp covers title or action`);
          }
        }
      }
      for (const button of document.querySelectorAll('#parent-lock-btn, #clock-expand, .stamp-cta-btn, .undo-hold-btn, #after-school-play button')) {
        if (!button.getClientRects().length) continue;
        const bounds = box(button);
        if (bounds.width < 44 || bounds.height < 44) issues.push(`${button.className || button.id}: touch size`);
        const target = document.elementFromPoint(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
        if (contains(viewport, bounds) && !button.contains(target)) issues.push(`${button.className || button.id}: center obscured`);
      }
      return issues;
    }""")


def reachable_controls(page):
    # Batch geometry probes, keeping the same scroll, visibility and hit checks.
    problems = page.locator(
        '#parent-lock-btn, #clock-expand, .stamp-cta-btn, .undo-hold-btn, #after-school-play button'
    ).evaluate_all("""buttons => {
      const problems = [];
      for (const el of buttons) {
        if (!el.getClientRects().length || getComputedStyle(el).visibility !== 'visible') continue;
        el.scrollIntoView({block: 'center', behavior: 'instant'});
        const r = el.getBoundingClientRect();
        if (r.top < 0 || r.bottom > innerHeight || r.left < 0 || r.right > innerWidth
          || !el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))) {
          problems.push(el.id || el.className);
        }
      }
      document.querySelector('#dashboard-shell').scrollTop = 0;
      return problems;
    }""")
    assert not problems, problems


@pytest.mark.parametrize("size", SIZES, ids=lambda size: f"{size[0]}x{size[1]}")
@pytest.mark.parametrize('reduced_motion', ['reduce', 'no-preference'])
def test_product_viewport_cards_touch_and_parent_focus(browser_and_url, size, reduced_motion):
    context, page, url, errors = open_weather_page(browser_and_url, size, has_touch=True, reduced_motion=reduced_motion)
    issues = {}
    parent = page.locator('#parent-dialog')
    shell = page.locator('#dashboard-shell')
    prefix = f"viewport-{size[0]}x{size[1]}-{reduced_motion}"
    try:
        page.goto(url)
        page.evaluate("async () => {await document.fonts.load('400 16px \"Pretendard Offline\"');await document.fonts.ready;}")
        for label, routine in [('등원', 'morning'), ('하원', 'after_school')]:
            if routine == 'after_school':
                open_settings(page)
                parent.get_by_role('tab', name=label, exact=True).tap()
                parent.locator('#btn-open-routine').tap()
            expect(shell).to_have_attribute('data-routine-id', routine)
            assert_complete_forecast(page, routine == 'after_school')
            issues[routine + '-initial'] = layout_issues(page)
            screenshot(page, prefix + '-' + routine + '-initial')
            reachable_controls(page)
            active = page.locator('.step-card[aria-current="step"]')
            first_id = active.get_attribute('data-step-id')
            page.clock.fast_forward(350)
            active.locator('.stamp-cta-btn').tap()
            expect(page.locator(f'[data-step-id="{first_id}"]')).to_have_attribute('data-step-state', 'done')
            issues[routine + '-stamped'] = layout_issues(page)
            screenshot(page, prefix + '-' + routine + '-stamped')
            reachable_controls(page)
            expect(page.locator('.step-card.is-locked').first).to_have_css('pointer-events', 'none')
            for _ in range(3):
                active = page.locator('.step-card[aria-current="step"]')
                last_id = active.get_attribute('data-step-id')
                page.clock.fast_forward(350)
                active.locator('.stamp-cta-btn').tap()
                expect(page.locator(f'[data-step-id="{last_id}"]')).to_have_attribute('data-step-state', 'done')
            page.clock.fast_forward(4000)
            issues[routine + '-complete'] = layout_issues(page)
            screenshot(page, prefix + '-' + routine + '-complete')
            undo = page.locator('.undo-hold-btn')
            undo.focus()
            page.keyboard.down('Space')
            page.clock.fast_forward(1510)
            page.keyboard.up('Space')
            expect(page.locator(f'[data-step-id="{last_id}"]')).to_have_attribute('data-step-state', 'pending')
            issues[routine + '-undo'] = layout_issues(page)
            screenshot(page, prefix + '-' + routine + '-undo')
            reachable_controls(page)

            # Use a real browser touch sequence for the parent lock at its measured location.
            lock = page.locator('#parent-lock-btn')
            lock.evaluate("el => el.scrollIntoView({block: 'center'})")
            bounds = lock.bounding_box()
            cdp = context.new_cdp_session(page)
            cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [
                {'x': bounds['x'] + bounds['width'] / 2, 'y': bounds['y'] + bounds['height'] / 2}]})
            page.clock.fast_forward(3010)
            cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
            expect(parent).to_be_visible()
            selected = parent.get_by_role('tab', name=label, exact=True)
            expect(selected).to_be_focused()
            for key, name in [('Home', '등원'), ('End', '하원'), ('ArrowRight', '등원'), ('ArrowLeft', '하원')]:
                page.keyboard.press(key)
                expect(parent.get_by_role('tab', name=name, exact=True)).to_be_focused()
                expect(parent.get_by_role('tabpanel')).to_have_count(1)
                expect(shell).to_have_attribute('data-routine-id', routine)
            parent.get_by_role('tab', name=label, exact=True).tap()
            screenshot(page, prefix + '-' + routine + '-settings')
            for target in [parent.locator('#btn-close-dialog'), parent.locator('#btn-save-close'), selected]:
                expect(target).to_be_in_viewport(ratio=1)
                rect = target.bounding_box()
                assert rect['width'] >= 44 and rect['height'] >= 44
            body = parent.locator('.dialog-body')
            assert body.evaluate('(el) => el.scrollWidth <= el.clientWidth + 1')
            # Tab into the active panel, then test native focus scrolling to its last file input.
            selected.focus()
            page.keyboard.press('Tab')
            expect(parent.locator('#btn-open-routine')).to_be_focused()
            file_input = parent.locator('#custom-image-grid input[type="file"]').last
            file_input.focus()
            expect(file_input).to_be_focused()
            screenshot(page, prefix + '-' + routine + '-settings-file-focus')
            issues[routine + '-file-focus'] = file_input.evaluate("""input => {
              const label = input.closest('label').getBoundingClientRect();
              const body = input.closest('.dialog-body').getBoundingClientRect();
              return label.top < body.top || label.bottom > body.bottom
                ? [`file label clipped: ${JSON.stringify({label: label.toJSON(), body: body.toJSON()})}`] : [];
            }""")
            for control in parent.locator('input[type="file"]:visible').all():
                control.focus()
                assert control.evaluate("""input => {
                  const label = input.closest('label').getBoundingClientRect();
                  const body = input.closest('.dialog-body').getBoundingClientRect();
                  return document.activeElement === input && label.top >= body.top && label.bottom <= body.bottom
                    && ['btn-close-dialog', 'btn-save-close'].every(id => {
                      const r = document.getElementById(id).getBoundingClientRect();
                      return r.width > 0 && r.height > 0 && r.top >= 0 && r.bottom <= innerHeight
                        && r.left >= 0 && r.right <= innerWidth;
                    });
                }""")
            page.keyboard.press('Escape')
            expect(parent).to_be_hidden()
            expect(lock).to_be_focused()
            cdp.detach()
        assert not errors, errors
    finally:
        directory = os.getenv('FAMILY_DASHBOARD_VISUAL_DIR')
        if directory:
            Path(directory, prefix + '-issues.json').write_text(json.dumps(issues, ensure_ascii=False, indent=2), encoding='utf-8')
        context.close()
    assert not any(issues.values()), issues


@pytest.mark.parametrize('routine', ['morning', 'after_school'])
def test_short_viewport_scrolls_with_native_touch(browser_and_url, routine):
    context, page, url, errors = open_weather_page(browser_and_url, (569, 800), has_touch=True)
    try:
        page.goto(url)
        expect(page.locator('.stamp-cta-btn')).to_be_visible()
        if routine == 'after_school':
            open_settings(page)
            page.get_by_role('tab', name='하원', exact=True).tap()
            page.locator('#btn-open-routine').tap()
        shell = page.locator('#dashboard-shell')
        expect(shell).to_have_attribute('data-routine-id', routine)
        shell.evaluate('el => el.scrollTop = 0')
        cdp = context.new_cdp_session(page)
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': 535, 'y': 650}]})
        for y in range(620, 289, -30):
            cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': 535, 'y': y}]})
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
        page.clock.run_for(100)
        screenshot(page, 'viewport-569x800-' + routine + '-native-scroll')
        assert shell.evaluate('el => el.scrollTop') > 30
        assert not errors, errors
    finally:
        context.close()
