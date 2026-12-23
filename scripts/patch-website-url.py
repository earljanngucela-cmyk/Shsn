#!/usr/bin/env python3
"""Add the Privacy & Security Website URL preference to the VesperAI WebView source."""
from pathlib import Path
import sys


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: patch-website-url.py <project-directory>")

    project = Path(sys.argv[1])
    web_root = project / "app/src/main/assets/vesper"
    app_path = web_root / "src/app.js"
    html_path = web_root / "index.html"
    if not app_path.is_file() or not html_path.is_file():
        raise SystemExit(f"VesperAI web source was not found under {web_root}")

    app = app_path.read_text(encoding="utf-8")
    html = html_path.read_text(encoding="utf-8")

    helper_marker = "function savedTheme() {"
    helper_block = """function websiteUrlEnabled(userId = state.user?.id || 'anonymous') {
  try { return localStorage.getItem(preferenceKey('website-url', userId)) !== 'false'; }
  catch { return true; }
}
function getWebsiteBaseUrl() {
  return websiteUrlEnabled()
    ? 'https://hidden-dew-3c83.vesperai.workers.dev/'
    : 'https://beamish-torte-c2c7c9.netlify.app/';
}
function paintWebsiteUrlToggle() {
  const button = $('website-url-enabled');
  if (!button) return;
  const enabled = websiteUrlEnabled();
  button.classList.toggle('active', enabled);
  button.setAttribute('aria-pressed', String(enabled));
}
"""

    if "function getWebsiteBaseUrl()" not in app:
        if app.count(helper_marker) != 1:
            raise SystemExit("Could not safely locate the saved-preferences helper insertion point in app.js")
        app = app.replace(helper_marker, helper_block + helper_marker, 1)

    legacy_share_url = "new URL('https://beamish-torte-c2c7c9.netlify.app/')"
    if legacy_share_url in app:
        app = app.replace(legacy_share_url, "new URL(getWebsiteBaseUrl())")
    elif "new URL(getWebsiteBaseUrl())" not in app:
        raise SystemExit("Could not find the existing website URL in the share-link functions")

    # These are the short and compressed assistant-message and conversation share links.
    share_url_calls = app.count("new URL(getWebsiteBaseUrl())")
    if share_url_calls != 4:
        raise SystemExit(f"Expected 4 share-link URL call sites after patching; found {share_url_calls}")

    security_start = html.find('<div id="security-modal"')
    if security_start < 0:
        raise SystemExit("Could not find the Privacy & Security modal in index.html")
    security_end = html.find('</section></div>', security_start)
    if security_end < 0:
        raise SystemExit("Could not find the end of the Privacy & Security modal")
    security_modal = html[security_start:security_end]
    password_anchor = '<div class="settings-divider"></div><h3 class="settings-section-title">Password</h3>'
    if 'id="website-url-enabled"' not in security_modal:
        if security_modal.count(password_anchor) != 1:
            raise SystemExit("Could not safely locate the Password section inside Privacy & Security")
        website_url_row = (
            '<div class="settings-divider"></div>'
            '<div class="settings-row"><div><strong>Website URL</strong>'
            '<p>When enabled, newly created share links use the Cloudflare Workers website address. '
            'Turn it off to use the existing website address.</p></div>'
            '<button id="website-url-enabled" class="switch" type="button" '
            'aria-pressed="true" aria-label="Use Cloudflare website URL"><span></span></button></div>'
            '<div class="settings-divider"></div>'
        )
        security_modal = security_modal.replace(
            password_anchor,
            website_url_row + '<h3 class="settings-section-title">Password</h3>',
            1
        )
        html = html[:security_start] + security_modal + html[security_end:]

    security_open = "$('security-open').onclick = () => { closeModal('settings-modal'); $('security-modal').classList.remove('hidden'); $('password-change-status').textContent = ''; };"
    if "$('website-url-enabled').onclick" not in app:
        if app.count(security_open) != 1:
            raise SystemExit("Could not safely locate the Privacy & Security open handler in app.js")
        preference_handler = """$('website-url-enabled').onclick = () => {
    const enabled = !websiteUrlEnabled();
    try { localStorage.setItem(preferenceKey('website-url'), String(enabled)); }
    catch (error) { showToast('Could not save the Website URL preference on this device.', 'error'); return; }
    paintWebsiteUrlToggle();
    showToast(enabled ? 'Cloudflare website URL enabled for new share links.' : 'Existing website URL enabled for new share links.', 'success');
  };
  """
        app = app.replace(security_open, security_open + "\n  " + preference_handler.rstrip(), 1)

    security_open_with_paint = security_open.replace(
        "$('password-change-status').textContent = '';",
        "$('password-change-status').textContent = ''; paintWebsiteUrlToggle();"
    )
    if security_open in app:
        app = app.replace(security_open, security_open_with_paint, 1)

    if app.count("$('website-url-enabled').onclick") != 1:
        raise SystemExit("Website URL toggle handler was not installed exactly once")
    if 'id="website-url-enabled"' not in html:
        raise SystemExit("Website URL toggle UI was not installed")

    app_path.write_text(app, encoding="utf-8")
    html_path.write_text(html, encoding="utf-8")
    print("Website URL preference patched successfully.")
    print(f"Share-link URL call sites: {share_url_calls}")


if __name__ == "__main__":
    main()
