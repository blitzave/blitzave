// BlitZave — Transactions (#/transactions). The list does everything
// (components/transactions-list.js); this page only reads where another one
// pointed: #/transactions?category=5&month=2026-10, &tag=, &account=, and
// &day=2026-12-17 from Home's ring, which is brought into view.

import { mountTransactions } from "../components/transactions-list.js";

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;
const DAY = /^\d{4}-(0[1-9]|1[0-2])-\d{2}$/;

export function render(root, params = {}) {
  mountTransactions(root, {
    filters: {
      month: MONTH.test(params.month || "") ? params.month : "",
      day: DAY.test(params.day || "") ? params.day : "",
      categoryId: params.category || "",
      tagId: params.tag || "",
      accountId: params.account || "",
    },
  });
}
