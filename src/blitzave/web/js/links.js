// BlitZave — the public site's pages the app links to. A link goes online only
// when it's clicked, in the user's browser, and is never framed in here.

const SITE = "https://blitzave.github.io/blitzave/";

export const GUIDE_URL = `${SITE}guide/`;

// The site's feedback form, which emails the maintainer through Web3Forms. It
// stays there on purpose: a form in here would need the page rules (api/app.py)
// to let a page full of money data send to an outside host.
export const FEEDBACK_URL = `${SITE}#feedback`;
