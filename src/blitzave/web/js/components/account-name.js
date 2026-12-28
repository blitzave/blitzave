// BlitZave — an account's names, said the same way on every page.
//
// The name leads: the one you gave the account, or SimpleFIN's until you do.
// What says which account it really is stays beside it, quietly: the bank,
// and SimpleFIN's own name once yours is different.
//
// Last four digits are shown only when SimpleFIN's name has them. When it
// doesn't, account_number is the end of SimpleFIN's id, not a number the bank
// would know (sources/simplefin.py).
//
// Every function takes an account as GET /api/accounts gives it, or anything
// with the same fields. Plain text in, plain text out: callers escape it.

export function accountName(account) {
  return account.name || account.display_name || "";
}

/** The name without the number at its end: "Everyday Checking" for "Everyday
    Checking ...4821". Beside it, bankLine() says the number. */
export function shortName(account) {
  const name = accountName(account);
  return name.replace(/\s*(\.{2,}|…|•+|\*+|x+)\s*\d{2,}$/i, "").trim() || name;
}

/** The quiet line under a shortName(): "Juniper Credit Union ...4821", or
    "Harbor Bank, Emergency Savings ...6150" once the name is your own. */
export function bankLine(account) {
  const source = accountSource(account);
  const digits = account.account_number || "";
  const cut = shortName(account) !== accountName(account) && accountName(account).endsWith(digits);
  return digits && cut && !source.includes(digits) ? `${source} ...${digits}`.trim() : source;
}

/** SimpleFIN's name for it, once you've given it your own. Otherwise "". */
export function simplefinName(account) {
  const original = account.simplefin_name || "";
  return original === accountName(account) ? "" : original;
}

/** The bank. "" when it isn't known, or is only the account's name again
    (an account changed from card to asset can come back that way). */
export function bankName(account) {
  const bank = account.bank_name || account.issuer_name || "";
  return bank === "Unknown" || bank === accountName(account) || bank === account.simplefin_name
    ? ""
    : bank;
}

/** The quiet line under a name: "Harbor Bank, Emergency Savings ...6150".
    Never says the bank twice; "" when the name already says it all. */
export function accountSource(account) {
  const original = simplefinName(account);
  const bank = bankName(account);
  const said = `${accountName(account)} ${original}`.toLowerCase();
  return [said.includes(bank.toLowerCase()) ? "" : bank, original].filter(Boolean).join(", ");
}

/** One line, for a table cell or a picker: "Rainy day ...6150". */
export function accountLabel(account) {
  const name = accountName(account);
  const digits = account.account_number || "";
  const real = digits && (account.simplefin_name || "").includes(digits);
  return real && !name.includes(digits) ? `${name} ...${digits}` : name;
}

/** What to send for a name as typed: undefined when nothing changed, null to
    go back to SimpleFIN's, otherwise the new name. */
export function nameToSend(account, typed) {
  const name = typed.trim();
  if (name === accountName(account) || name === shortName(account)) return undefined;
  if (name && name !== account.simplefin_name) return name;
  return simplefinName(account) ? null : undefined;
}
