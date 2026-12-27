// Runs before each page. It takes away what gives a web page inside a Mac app away. The pages
// themselves don't change, and in a browser they behave as web pages should.
{
  // WebKit's own menu offers Reload and Back. It stays where it is useful: in text fields and
  // on selected text (Copy, Look Up).
  document.addEventListener("contextmenu", (event) => {
    const inField = event.target.closest?.("input, textarea");
    if (!inField && getSelection().isCollapsed) event.preventDefault();
  });
  // Links and pictures don't come away under the pointer.
  document.addEventListener("dragstart", (event) => event.preventDefault());

  const look = new CSSStyleSheet();
  look.replaceSync(`
    :root { --top: 52px; } /* room for the window's three buttons */
    html { overscroll-behavior: none; }
    .side, .head, .bar, button { -webkit-user-select: none; cursor: default; }
    .side a { cursor: default; }
  `);
  document.adoptedStyleSheets = [look];

  // There is no title bar, so the empty top of the page moves the window, and a double-click
  // there zooms it (title_bar.rs).
  const TOP = 52;
  const PRESSED = "a, button, input, textarea, select, label, summary, [role], [tabindex='0']";
  document.addEventListener("mousedown", (event) => {
    if (event.button || event.clientY > TOP || event.target.closest?.(PRESSED)) return;
    event.preventDefault();
    fetch(event.detail === 2 ? "/window/zoom" : "/window/drag", { method: "POST" });
  });
}
