// BlitZave — light or dark, set on <html> before the first paint (a plain
// script in the head, so the page never flashes the other one).
//
// "bz.theme" holds what was chosen: "light", "dark", or nothing at all, which
// means follow the device. The sidebar's menu and Settings change it.
(() => {
  const device = matchMedia("(prefers-color-scheme: dark)");
  const show = () => {
    const chosen = localStorage.getItem("bz.theme");
    const theme = chosen || (device.matches ? "dark" : "light");
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]').content = theme === "dark" ? "#0a1018" : "#ebf1f9";
  };
  show();
  device.addEventListener("change", show);
  window.__bzTheme = {
    /** "light", "dark" or "auto". */
    get chosen() {
      return localStorage.getItem("bz.theme") || "auto";
    },
    get dark() {
      return document.documentElement.dataset.theme === "dark";
    },
    choose(theme) {
      if (theme === "auto") localStorage.removeItem("bz.theme");
      else localStorage.setItem("bz.theme", theme);
      show();
    },
  };
})();
