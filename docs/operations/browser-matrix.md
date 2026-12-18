# Browser compatibility matrix

## Locked automated run

Baseline recorded on 2026-12-18. Do not update Playwright or browser binaries during a test run; record a new baseline when versions change.

| Target | Exact version / device | Coverage | Status |
|---|---|---|---|
| Playwright | 1.66.0, pinned by `pnpm-lock.yaml` | Runner and viewport emulation | Locked |
| Desktop Chromium | Chrome for Testing 160.0.8195.19 (Playwright Chromium revision 1259) | Core answer flow at 360, 390, 768, and 1440 CSS px; answer limits, paste, formula text, save and refresh | Automated |
| Desktop Edge | Microsoft Edge 159.0.4402.55 | Same Playwright suite through the installed `msedge` channel | Automated |
| Desktop Google Chrome stable | Not installed separately in this environment | No stable branded Chrome run; Chromium coverage uses Playwright's Chrome for Testing binary | Pending separate machine |
| Desktop Safari | Not available on Windows 11 | Requires macOS Safari | Pending macOS device |
| iOS Safari | Physical iPhone/iPad not attached | System keyboard, Chinese IME composition, paste, rotation and save recovery | Manual check required |
| Android Chrome | Physical Android device/ADB not attached | System keyboard, Chinese IME composition, paste, rotation and save recovery | Manual check required |

Test host: Windows 11 Pro x64, build 26200. The browser binaries, Playwright version, host OS and viewport sizes form one locked run; rerun and record the matrix after any upgrade.

## Automated checks

Run from the repository root:

```powershell
pnpm --dir apps/web exec playwright test tests/e2e/responsive.spec.ts tests/e2e/answer-limits.spec.ts
```

The responsive test checks the answer screen at 360, 390, 768 and 1440 CSS pixels and fails on horizontal overflow. Boundary tests use single-code-point emoji: 2,000 short-answer and 8,000 long-answer code points are accepted; the next inserted or pasted code point is rejected with a visible message and the existing answer remains unchanged. Formula cases include multiline Latin notation and Unicode Greek/math symbols. Autosave is checked by observing the server save; refresh recovery is checked by reopening the active attempt and reading the server answer.

Playwright fills ordinary Chinese text and formula content. It does not reproduce a phone's native IME composition or software keyboard, so those checks stay manual on a physical device.

## Physical-device record

Before a pilot, fill one row per device and keep the version fixed throughout the run.

| Device model | OS version | Browser version | Viewports/orientation | IME and keyboard | Save/refresh result | Tester/date |
|---|---|---|---|---|---|---|
| iPhone/iPad: record at test | iOS/iPadOS: record at test | Safari: record at test | 360/390 CSS px; portrait and landscape | Chinese composition, candidate selection, keyboard visibility | Record pass/fail and issue | Pending |
| Android: record at test | Android: record at test | Chrome: record at test | 360/390 CSS px; portrait and landscape | Chinese composition, candidate selection, keyboard visibility | Record pass/fail and issue | Pending |
