import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  loadPersistedNavTheme,
  persistNavTheme,
  syncThemeDocumentAssets,
  THEME_STORAGE_KEY,
} from './ThemeToggle';

describe('ThemeToggle persistence (ZER-658)', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    window.localStorage.clear();
    document.head.innerHTML = '';
    vi.restoreAllMocks();
  });

  it('无存储值时回退到默认浅色', () => {
    expect(loadPersistedNavTheme()).toBe('light');
    expect(loadPersistedNavTheme('realDark')).toBe('realDark');
  });

  it('持久化后可读回深色偏好', () => {
    persistNavTheme('realDark');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('realDark');
    expect(loadPersistedNavTheme()).toBe('realDark');
  });

  it('迁移旧品牌的主题偏好且不覆盖新键', () => {
    window.localStorage.setItem('outlook.navTheme', 'realDark');
    expect(loadPersistedNavTheme()).toBe('realDark');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('realDark');

    window.localStorage.setItem(THEME_STORAGE_KEY, 'light');
    expect(loadPersistedNavTheme()).toBe('light');
  });

  it('非法存储值回退到默认值', () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, 'purple');
    expect(loadPersistedNavTheme()).toBe('light');
  });

  it('localStorage 不可用时静默回退', () => {
    vi.spyOn(window.localStorage, 'getItem').mockImplementation(() => {
      throw new Error('unavailable');
    });
    expect(loadPersistedNavTheme()).toBe('light');

    vi.spyOn(window.localStorage, 'setItem').mockImplementation(() => {
      throw new Error('unavailable');
    });
    expect(() => persistNavTheme('realDark')).not.toThrow();
  });

  it.each([
    ['light', '#F8FAFC', '/logo-light.svg'],
    ['realDark', '#020617', '/logo-dark.svg'],
  ] as const)('同步 %s 主题的浏览器颜色和 favicon', (theme, color, icon) => {
    document.head.innerHTML = `
      <meta name="theme-color" content="#2563EB" />
      <link rel="shortcut icon" href="/favicon.ico" />
      <link rel="icon" type="image/svg+xml" href="/logo.svg" />
    `;

    syncThemeDocumentAssets(theme);

    expect(
      document
        .querySelector('meta[name="theme-color"]')
        ?.getAttribute('content'),
    ).toBe(color);
    expect(
      Array.from(
        document.querySelectorAll(
          'link[rel="icon"], link[rel="shortcut icon"]',
        ),
      ).map((node) => node.getAttribute('href')),
    ).toEqual([icon, icon]);
  });

  it('head 缺少节点时补齐主题颜色和 favicon', () => {
    document.head.innerHTML = '';

    syncThemeDocumentAssets('realDark');

    expect(document.querySelectorAll('meta[name="theme-color"]')).toHaveLength(
      1,
    );
    expect(document.querySelectorAll('link[rel="icon"]')).toHaveLength(1);
    expect(document.querySelector('link[rel="icon"]')).toHaveAttribute(
      'type',
      'image/svg+xml',
    );
  });
});
