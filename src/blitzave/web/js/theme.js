// BlitZave — light or dark, set on <html> before the first paint (a plain
// script in the head, so the page never flashes the other one).
//
// "bz.theme" holds what was chosen: "light", "dark", or "auto", which follows the
// device. Nothing chosen is light. The sidebar's menu and Settings change it.
(() => {
  const device = matchMedia("(prefers-color-scheme: dark)");
  const chosen = () => localStorage.getItem("bz.theme") || "light";
  const show = () => {
    const theme = chosen() === "auto" ? (device.matches ? "dark" : "light") : chosen();
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]').content = theme === "dark" ? "#0a1018" : "#ebf1f9";
  };
  show();
  device.addEventListener("change", show);
  window.__bzTheme = {
    /** "light", "dark" or "auto". */
    get chosen() {
      return chosen();
    },
    get dark() {
      return document.documentElement.dataset.theme === "dark";
    },
    choose(theme) {
      localStorage.setItem("bz.theme", theme);
      show();
    },
  };
})();
