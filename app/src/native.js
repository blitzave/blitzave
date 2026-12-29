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
    html { overscroll-behavior: none; }
    .side, .head, .bar, button { -webkit-user-select: none; cursor: default; }
    .side a { cursor: default; }
    .main { box-shadow: inset 0 1px 0 var(--edge); } /* where the window's header ends */
  `);
  document.adoptedStyleSheets = [look];

  // The window's header is macOS's own, so it is told which look was picked (title_bar.rs).
  const tellHeader = () => fetch(`/window/${localStorage.getItem("bz.theme") || "light"}`, { method: "POST" });
  tellHeader();
  addEventListener("bz-theme", tellHeader);
}
