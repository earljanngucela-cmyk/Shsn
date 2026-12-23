from pathlib import Path
import base64
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project")
scripts = Path(__file__).resolve().parent
app_path = project / "app/src/main/assets/vesper/src/app.js"
css_path = project / "app/src/main/assets/vesper/styles.css"
app = app_path.read_text(encoding="utf-8")
css = css_path.read_text(encoding="utf-8")

if "function closeAssistantMessagePanels()" not in app:
    parts = [(scripts / "message-actions-part-1.txt").read_text(encoding="utf-8")]
    for index in (2, 3, 4):
        encoded = (scripts / f"message-actions-part-{index}.b64").read_text(encoding="ascii")
        parts.append(base64.b64decode(encoded).decode("utf-8"))
    action_block = "".join(parts)

    state_anchor = "let activeUserMessageLongPress = null;\n"
    state_addition = """let activeUserMessageLongPress = null;
let assistantMessageActionPanel = null;
let speechPlaybackToken = 0;
let speechPlaybackTimer = null;
let speechPlayerElement = null;
let pendingSharedMessageToken = (() => {
  let token = '';
  try {
    const url = new URL(window.location.href);
    token = url.searchParams.get('vesper-share') || '';
    if (token) {
      try { sessionStorage.setItem('vesper.pending-shared-message', token); } catch {}
      url.searchParams.delete('vesper-share');
      try { window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`); } catch {}
      return token;
    }
    return sessionStorage.getItem('vesper.pending-shared-message') || '';
  } catch { return token; }
})();
"""
    if app.count(state_anchor) != 1:
        raise SystemExit("Could not find the existing user-message action state anchor.")
    app = app.replace(state_anchor, state_addition, 1)

    old_start = "function makeMessageActionButton(kind, message) {"
    old_end = "function openUserMessageActionPanel(wrapper) {"
    start = app.find(old_start)
    end = app.find(old_end, start + len(old_start))
    if start < 0 or end < 0:
        raise SystemExit("Could not locate the existing assistant message-action functions.")
    app = app[:start] + action_block + app[end:]

    loaded = "    state.chats = loadedChats;\n    renderRecentChats();\n"
    loaded_add = loaded + """    if (pendingSharedMessageToken) {
      const openedSharedMessage = await consumePendingSharedMessage(user);
      if (openedSharedMessage) {
        await renderLibraryCounts();
        await memoryLoadPromise;
        return;
      }
    }
"""
    if app.count(loaded) != 1:
        raise SystemExit("Could not locate the post-login chat-loading point.")
    app = app.replace(loaded, loaded_add, 1)

    for signature in ("function startNewChat() {", "async function openChat(chatId) {"):
        needle = signature + "\n  closeUserMessageActionPanel();\n"
        if app.count(needle) != 1:
            raise SystemExit(f"Could not locate navigation close hook: {signature}")
        app = app.replace(needle, needle + "  closeAssistantMessagePanels();\n", 1)

    old_dismiss = """  document.addEventListener('pointerdown', event => {
    if (userMessageActionPanel && !userMessageActionPanel.contains(event.target)) closeUserMessageActionPanel();
  });
  window.addEventListener('resize', closeUserMessageActionPanel);
"""
    new_dismiss = """  document.addEventListener('pointerdown', event => {
    if (userMessageActionPanel && !userMessageActionPanel.contains(event.target)) closeUserMessageActionPanel();
  });
  document.addEventListener('pointerdown', event => {
    const target = event.target;
    if (assistantMessageActionPanel && !assistantMessageActionPanel.contains(target) && !target.closest?.('.assistant-message-more-button')) closeAssistantMessagePanels();
  });
  window.addEventListener('resize', () => { closeUserMessageActionPanel(); closeAssistantMessagePanels(); });
"""
    if app.count(old_dismiss) != 1:
        raise SystemExit("Could not locate the existing message-panel dismissal hooks.")
    app = app.replace(old_dismiss, new_dismiss, 1)

    old_escape = "document.addEventListener('keydown', event => { if (event.key === 'Escape') { closeUserMessageActionPanel(); document.querySelectorAll('.modal-backdrop')"
    new_escape = "document.addEventListener('keydown', event => { if (event.key === 'Escape') { closeUserMessageActionPanel(); closeAssistantMessagePanels(); document.querySelectorAll('.modal-backdrop')"
    if app.count(old_escape) != 1:
        raise SystemExit("Could not locate the Escape-key panel close handler.")
    app = app.replace(old_escape, new_escape, 1)
    app_path.write_text(app, encoding="utf-8")

if "Assistant response actions: copy, audio, share, and a protected vertical More panel." not in css:
    css_add = (scripts / "message-actions.css").read_text(encoding="utf-8")
    css_path.write_text(css.rstrip() + "\n\n" + css_add + "\n", encoding="utf-8")

print("Installed assistant copy/audio/share/More actions, share-link import, branching, and audio player.")
