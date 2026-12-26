// A session that ended while the page was open. The endpoints of a searched
// list, a stub, a textarea check and a row save answer with a fragment, and
// login_required redirects them. fetch follows the redirect, and the login page
// would land in the dropdown or in place of the row. The browser goes to that
// page instead, and comes back to this one after the login.

// The login page that `response` was redirected to, or null. login_required
// asks it to return to the endpoint, which is no page of its own.
export const loginUrl = (response, endpoint) => {
  if (!response.redirected) return null;
  const path = new URL(endpoint, document.baseURI).pathname;
  const url = new URL(response.url);
  for (const [name, value] of url.searchParams) {
    if (!value.split("?")[0].endsWith(path)) continue;
    url.searchParams.set(name, location.pathname + location.search);
    return url;
  }
  return null;
};

if (typeof document !== "undefined" && !document._formworkLogin) {
  document._formworkLogin = true;
  document.addEventListener("htmx:before:response", (event) => {
    const { sourceElement: source, request, response, formworkQuery } = event.detail.ctx;
    // A check runs while the user types, and leaving then would lose the text.
    const check = source?.matches?.(".validated-textarea textarea");
    if (!check && formworkQuery === undefined && !source?.matches?.("[data-formset-row]")) return;
    const url = loginUrl(response.raw, request.action);
    if (!url) return;
    event.preventDefault();
    if (!check) location.assign(url);
  });
}
