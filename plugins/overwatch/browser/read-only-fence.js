// Puts a fence around a browser session: reads go out, writes are stopped in
// the browser. For walking a site where other people work.
//
// Start it between the sign-in and the first screen:
//   playwright-cli -s=shop1 --raw run-code --filename=read-only-fence.js
// It holds for every tab until the session is closed, and a second run changes
// nothing.
//
// The list of what it stopped, as code for run-code:
//   async page => page.context().fence.stopped
//
// Some reads travel as POST: a search, a GraphQL query, the refresh of a
// session. Let one path through, as a regular expression over the path, as
// narrow as it goes and before the fence is up:
//   async page => { page.context().fenceLets = '^/session/refresh$' }
//
// Know its limits:
// - An error on the screen after a stopped write is the fence, not a finding.
// - A GET that changes something passes, a sign-out link for example.
// - WebSocket messages pass, and so does what a service worker sends. The
//   answer of this file says when the site has a service worker.
// - Routes added later run first. End them in fulfill or fallback: continue
//   would carry a write past the fence.
// - run-code has no URL, require or setTimeout. A handler that throws leaves
//   its request hanging without a word.
async (page) => {
  const context = page.context()
  if (context.fence) return 'the fence is up already, stopped so far: ' + context.fence.stopped.length
  // a pattern that does not compile throws here, while nothing claims to be fenced
  const lets = context.fenceLets ? new RegExp(context.fenceLets) : null
  const stopped = []
  await context.route('**/*', (route) => {
    const method = route.request().method()
    const path = route.request().url().replace(/^\w+:\/\/[^/?#]*/, '').replace(/[?#].*$/s, '') || '/'
    if (['GET', 'HEAD', 'OPTIONS'].includes(method) || (lets && lets.test(path))) return route.fallback()
    stopped.push(method + ' ' + path)
    return route.abort('blockedbyclient')
  })
  context.fence = { stopped }
  const workers = context.serviceWorkers ? context.serviceWorkers().length : 0
  return 'the fence is up' + (lets ? ', it lets through ' + lets.source : '') + (workers ? '. Careful: this site has a service worker, and its requests are not fenced' : '')
}
