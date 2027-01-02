export const meta = {
  name: 'ship',
  description: 'Builds up to 12 units of work: each in its own worktree, with one fresh review, an answer to every open point, a green gate and one pull request',
  whenToUse: 'Several changes to build, or a single one with enough risk for a separate reviewer. A small change is quicker without it.',
  phases: [{ title: 'Build' }, { title: 'Review' }, { title: 'Finish' }, { title: 'Push' }],
}

// args, an object:
//   ask, dir           the words of the owner; folder of this run, absolute
//   units: [{          1 to 12
//     key, repo, branch,   a name of its own; absolute path of the checkout; the new branch
//     brief,           a brief written by look, or one paragraph
//     base?,           for example origin/main; default the default branch of the remote
//     acceptance?: [], points that must hold
//     owns?: [],       files or folders it changes, from the root of the repository; two units never share one
//     gate?: [],       commands on top of the gate of the repository
//     worktree?,       default <repo>/.claude/worktrees/<branch>
//     light?, risky?,  light: small and mechanical. risky: over 600 lines, migration, access, delete, lock, money or messages going out, a store release, the interface of another service
//     stop? }]         pr or local; local stops before the push, for a screen the owner wants to see first
//   stop?, writers?    for all units; how many are built at the same time, default 4
// ---- common: the same lines in all five scripts, the tests compare them
const string = { type: 'string' }, strings = { type: 'array', items: string }, whole = { type: 'integer' }, yesno = { type: 'boolean' }
const oneOf = (...words) => ({ type: 'string', enum: words })
const shape = (properties, ...optional) => ({ type: 'object', properties, required: Object.keys(properties).filter(k => !optional.includes(k)) })
const many = (properties, ...optional) => ({ type: 'array', items: shape(properties, ...optional) })
const refuse = why => { throw new Error(why) }
const filled = s => typeof s === 'string' && s.trim() !== ''
// arguments arrive as an object, as JSON text of one, or as plain words
const unpack = words => { let v; try { v = JSON.parse(words) } catch (e) { v = null } return Object(v) === v ? v : words.trim() }
const given = typeof args === 'string' ? unpack(args) : args || {}
const holes = typeof given === 'string' ? [] : (JSON.stringify(given).match(/"<[^<>"]+>(?=["/])|__[A-Z][A-Z0-9_]*__/g) || []).filter(h => !/^__(DEV|PURE|FILE|LINE|DIR|NAME)__$/.test(h))
if (holes.length) refuse('the arguments still hold the placeholder ' + holes[0].replace('"', ''))
// a dead agent answers null: what the others found must survive it
const start = async (label, phase, model, schema, prompt, more = {}) => {
  try {
    const answer = await agent(prompt, { label, phase, model, schema, ...more })
    if (answer) return answer
    log(label + ' gave no answer')
  } catch (e) { log(label + ' died: ' + String((e && e.message) || e).slice(0, 200)) }
  return null
}
const quoted = A => 'Request of the owner, word for word: "' + A.ask + '"\n'
// ---- end of common

// ---- points: the same lines in review and ship, the tests compare them
const REVIEW = shape({
  verdict: oneOf('safe', 'fix_first', 'needs_live'), summary: string,
  read: { ...strings, description: 'the files you opened' },
  findings: many({
    severity: oneOf('critical', 'warning', 'nit'), sure: { ...yesno, description: 'true only when you traced the whole path' }, file: string, line: whole,
    quote: { ...string, description: 'the cited line, copied when you reread it; empty when you did not' }, what: string, reached: string, fix: string,
  }),
  paths: many({ rule: string, place: string, covered: yesno, harm: { ...string, description: 'what somebody meets there while it is not covered; empty when nothing can happen' } }),
  acceptance: many({ n: { ...whole, description: 'the number of the point' }, holds: oneOf('yes', 'no', 'only_live'), proof: { ...string, description: 'the test or the line that shows it' } }),
  live: { ...strings, description: 'what only a running system can show, as points somebody can test' },
  touches: { ...strings, description: 'functions, routes, columns, statuses and settings whose behaviour changes' },
})
const isNit = p => p.severity === 'nit'
// everything a review leaves open becomes one list; a missing row for an acceptance point is open too
const pointsOf = (answers, acceptance) => [
  ...answers.flatMap(a => a.findings).map(f => ({ ...f, sure: f.sure && filled(f.quote) })),
  ...answers.flatMap(a => a.paths).filter(p => !p.covered && filled(p.harm)).map(p => ({ severity: 'warning', kind: 'path', what: 'not covered: ' + p.rule + ' at ' + p.place, reached: p.harm })),
  ...acceptance.flatMap((point, i) => {
    const rows = answers.flatMap(a => a.acceptance).filter(r => r.n === i + 1), no = rows.find(r => r.holds === 'no')
    if (!no && rows.some(r => r.holds === 'only_live' || r.holds === 'yes' && filled(r.proof))) return []
    return [{ severity: 'warning', kind: 'acceptance', what: (no ? 'does not hold: ' : 'nobody showed that it holds: ') + point, reached: no ? no.proof : '' }]
  }),
  // a no to a point that is not on the list is an objection all the same
  ...answers.flatMap(a => a.acceptance).filter(r => r.holds === 'no' && !(r.n >= 1 && r.n <= acceptance.length)).map(r => ({ severity: 'warning', kind: 'acceptance', what: 'does not hold: ' + (r.proof || 'a point the reviewer did not name'), reached: r.proof })),
].map((p, i) => ({ id: 'P' + (i + 1), ...p }))
const liveOf = (answers, acceptance) => [...new Set([...answers.flatMap(a => a.live), ...acceptance.filter((point, i) => answers.some(a => a.acceptance.some(r => r.n === i + 1 && r.holds === 'only_live')))])]
const numbered = points => points.map((p, i) => (i + 1) + '. ' + p).join('; ')
const HALVES = ['\nTwo reviewers read this change. Your half: missed states, other paths, wrong refusals, the proof, and every acceptance point.',
  '\nTwo reviewers read this change. Your half: what other programs read, two things at once, access and stored data. The other one answers the acceptance points.']
// no file opened, or a complaint without a single point: that reviewer is asked once more
const usable = a => !!a && a.read.length > 0 && !(a.verdict === 'fix_first' && !pointsOf([a], []).length)
const readChange = async (key, prompt, risky) => {
  const halves = risky ? HALVES : [''], heard = []
  const answers = await parallel(halves.map((half, i) => async () => {
    for (const again of ['', ':again']) {
      const a = await start('review:' + key + (i ? ':2' : '') + again, 'Review', 'opus', REVIEW, prompt + half, { agentType: 'overwatch:reviewer', effort: 'high' })
      if (usable(a)) return a
      if (a) heard.push(a.summary)
    }
    return null
  }))
  const lost = halves.length - answers.filter(Boolean).length
  return { answers: answers.filter(Boolean), lost: lost ? lost + ' of ' + halves.length + ' reviewers died, opened nothing or named nothing, twice' + (heard.length ? '. Heard: ' + heard.join(' ') : '') : '' }
}
// ---- end of points

// ---- push: the same lines in ship and green, the tests compare them
const GATE_ROWS = many({ cmd: string, exit: whole, tail: { ...string, description: 'the last lines it printed' } })
const gateText = extra => 'The gate is the list of checks in the CLAUDE.md, AGENTS.md or CONTRIBUTING.md of the repository. Where none is written, it is what CI runs for the packages you touched. Commit first, then run the gate on that commit, every command by itself and never through a pipe, which would hide the exit code. gate has one row per command, head is the commit it ran on.'
  + (extra && extra.length ? ' These belong to it as well, repeat them word for word in cmd: ' + extra.join(' ; ') + '.' : '')
  + ' Repair the code, never the test, a baseline or a suppression. A repair is a new commit, and the gate runs again on it. Red after three tries: blocked.'
const isSha = s => /^[0-9a-f]{7,40}$/i.test(s || '')
const sameSha = (a, b) => isSha(a) && isSha(b) && (a.startsWith(b) || b.startsWith(a))
const gateSays = (done, extra) => {
  const red = done.gate.filter(g => g.exit !== 0), left = (extra || []).filter(cmd => !done.gate.some(g => g.cmd.includes(cmd)))
  if (!done.gate.length) return 'no gate was run'
  if (red.length) return 'the gate is red: ' + red.map(g => g.cmd + ' (exit ' + g.exit + ') ' + g.tail.slice(-200)).join('; ')
  return left.length ? 'the gate left out: ' + left.join(', ') : isSha(done.head) ? '' : 'the gate names no commit'
}
const PUSHED = shape({ pushed: yesno, head: string, pr_url: string, why: string })
// a second agent pushes, and only after the script has read the gate
const push = async (key, place, head, link) => {
  const p = await start('push:' + key, 'Push', 'sonnet', PUSHED, place + '\nThe gate was green on commit ' + head + '. When HEAD is another commit, or a tracked file has changes that are not committed, push nothing and say so. Otherwise push this branch once, without force, and never to the base branch. '
    + link + ' Do not merge, do not switch auto-merge on, do not wait for CI. head is what git ls-remote shows for the branch now.', { effort: 'low' })
  const why = !p ? 'the pushing agent died: look on the remote whether the branch is there' : !p.pushed ? 'not pushed: ' + (p.why || 'no reason given')
    : !sameSha(p.head, head) ? 'the gate ran on ' + head + ', the remote shows ' + (p.head || 'nothing') : link && !/^https:\/\/\S+\/pull\/\d+/.test(p.pr_url) ? 'the branch is pushed, but no link of a pull request came back' : ''
  return { why, head: p ? p.head : '', pr: p ? p.pr_url : '' }
}
// ---- end of push

const A = given
if (![A.ask, A.dir].every(filled) || !(Array.isArray(A.units) && A.units.length)) refuse('ship takes an object {ask, dir, units}, not words: tell the session what to build and it fills this in with the skill overwatch:work')
if (A.units.length > 12) refuse('ship takes 12 units at a time, these are ' + A.units.length)
const baseOf = x => x.base || 'the default branch of the remote (git remote show origin names it)'
const slug = s => String(s).replace(/[^\w.-]+/g, '-')
const repoOf = u => u.repo.replace(/\/+$/, '')
const tree = u => u.worktree || repoOf(u) + '/.claude/worktrees/' + slug(u.branch)
const taken = new Map()
const claim = (what, u) => { if (taken.has(what)) refuse(u.key + ' and ' + taken.get(what) + ' share ' + what); taken.set(what, u.key) }
const stopOf = u => u.stop || A.stop || 'pr'
const owned = []
for (const u of A.units) {
  const empty = ['key', 'repo', 'branch', 'brief'].find(k => !filled(u[k]))
  if (empty) refuse('unit ' + (u.key || '?') + ' has no ' + empty)
  if (['main', 'master', (u.base || '').replace(/^origin\//, '')].includes(u.branch)) refuse(u.key + ' would work directly on ' + u.branch + ': give it a branch of its own')
  claim('the key ' + slug(u.key), u); claim('the branch ' + u.branch + ' of ' + repoOf(u), u); claim('the worktree ' + tree(u), u)
  if (!['pr', 'local'].includes(stopOf(u))) refuse(u.key + ': stop is pr or local, not ' + stopOf(u))
  for (const f of u.owns || []) {
    const path = repoOf(u) + '/' + f.replace(/^\.?\/+/, '').replace(/\/+$/, '')
    const other = owned.find(o => o.key !== u.key && (o.path === path || o.path.startsWith(path + '/') || path.startsWith(o.path + '/')))
    if (other) refuse(u.key + ' and ' + other.key + ' both own ' + path + ': make them one unit')
    owned.push({ path, key: u.key })
  }
}

const notes = A.dir + '/inbox.md'
const points = u => u.acceptance || []
const head = u => quoted(A) + 'Unit ' + u.key + ' of the repository ' + repoOf(u) + ', worktree ' + tree(u) + ', base ' + baseOf(u) + '.\nBrief: ' + u.brief + '\nIt is done when: ' + (numbered(points(u)) || 'the brief is met') + '\n'

const BUILT = shape({ status: oneOf('built', 'in_flight', 'blocked'), why: string, files: strings, off_brief: { ...strings, description: 'where you left the brief, and why' }, questions: strings })
const build = u => {
  const others = owned.filter(o => o.key !== u.key && o.path.startsWith(repoOf(u) + '/')).map(o => o.path.slice(repoOf(u).length + 1) + ' (' + o.key + ')')
  return head(u) + '1. Is somebody on it already? Search the log of the base, the remote branches and the open and merged pull requests, for the symptom. If so return in_flight with the link and stop.\n'
    + '2. ' + (u.worktree ? 'Work only in the worktree above.' : 'Make the worktree: git fetch, then git worktree add --no-track with the new branch ' + u.branch + ' from the base. When it is there already, an earlier run of this unit left it: go on from what it holds.') + ' Check pwd before the first edit. Read the CLAUDE.md or AGENTS.md of the repository.\n'
    + '3. A rule, field, status or check rarely lives in one place. Search the code for all of them first, and bring them along in this change: forms, imports, copies, bulk actions, retries, deletion, timers, and the program that consumes the value.\n'
    + '4. For a defect write the test first and see it fail. For each value you read, a test says what happens when it is missing, empty, zero, late or refused.\n'
    + '5. Run the tests of the whole package you touch, and of those that import a helper you changed. The full gate comes later.\n'
    + '6. Before the last commit read ' + notes + ', which may not exist, and follow the lines that begin with ' + u.key + '.\n'
    + '7. Commit in the form this repository uses, one to three commits. Do not push.\n'
    + (others.length ? 'Reserved for other units, hands off: ' + others.join(', ') + '. If you cannot do without one of them, return blocked. ' : '')
    + 'The status blocked is also right when the owner has to choose something, or when the same check beat you three times.'
}

const FINISHED = shape({
  status: oneOf('ready', 'blocked'), why: string, answers: many({ id: string, answer: oneOf('fixed', 'rejected'), how: { ...string, description: 'name of the test for fixed, file:line for rejected' } }),
  head: string, gate: GATE_ROWS, files: { ...strings, description: 'files you changed yourself, with every file where you resolved a conflict, without those the merge of the base brought unchanged' }, live: strings, look_at: strings, questions: strings,
})
const note = u => A.dir + '/' + slug(u.key) + '.pr.md'
const finish = (u, b, open, nits, live) => head(u) + 'The change is built and reviewed. Finish it in the worktree.' + (b.off_brief.length ? ' The builder left the brief here: ' + b.off_brief.join('; ') + '.' : '') + '\n'
  + 'Open points: ' + JSON.stringify(open) + '\nNits, yours to take or leave: ' + JSON.stringify(nits) + '\nTo be seen live: ' + JSON.stringify(live) + '\n'
  + '1. Each open point gets one entry in answers, under its id. Go to its code first. Either fixed, and how names a test that fails when your repair is taken out, or rejected, and how cites the line that proves the point wrong. Repairs break things too: check who else calls the code and test the full package.\n'
  + '2. Read ' + notes + ' again for lines that begin with ' + u.key + '.\n'
  + '3. Merge the base into the branch, never rebase. A file where you resolved a conflict belongs in files. ' + gateText(u.gate) + '\n'
  + '4. When a screen changed, open it in both themes, look at the pictures, and put what the owner should open into look_at.\n'
  + '5. Write the text of the pull request to ' + note(u) + ', the title on the first line. Content: the effect for users, the proof (commands and the end of their output), rejected points with their reason, what remains to be watched after the deploy, and what a revert does not bring back, if there is such a thing (changed data, messages sent, a published version).\n'
  + 'Do not push: that comes after your answer. live lists what has to be proven on a running system, for a defect first the fault as it was reported.'

const unit = async u => {
  const row = { key: u.key, repo: repoOf(u), worktree: tree(u), files: [], touches: [], found: 0, unanswered: [], rejected: [], off_brief: [], live: [], look_at: [], questions: [] }
  const blocked = why => ({ ...row, status: 'blocked', why })
  const b = await start('build:' + u.key, 'Build', u.light ? 'sonnet' : 'opus', BUILT, build(u))
  if (!b) return blocked('the building agent died, its worktree may hold half of the work')
  Object.assign(row, { files: b.files, off_brief: b.off_brief, questions: b.questions })
  if (b.status !== 'built') return { ...row, status: b.status, why: b.why }
  if (!b.files.length) return blocked('it says built and names no file')

  const left = b.off_brief.length ? ' The builder left the brief here: ' + b.off_brief.join('; ') + '.' : ''
  const { answers, lost } = await readChange(u.key, head(u) + 'Review the change in the worktree against the base.' + left, u.risky)
  const all = pointsOf(answers, lost ? [] : points(u)), open = all.filter(p => !isNit(p)), live = liveOf(answers, points(u))
  const words = p => p.id + ' ' + (p.file ? p.file + ':' + p.line + ' ' : '') + p.what
  Object.assign(row, { touches: [...new Set(answers.flatMap(a => a.touches))], found: open.length, unanswered: open.map(words), live })
  if (lost) return blocked(lost + ', so nothing was pushed')

  const f = await start('finish:' + u.key, 'Finish', open.length && !u.light ? 'opus' : 'sonnet', FINISHED, finish(u, b, open, all.filter(isNit).map(words), live))
  if (!f) return blocked('the finishing agent died, its worktree may hold unfinished repairs')
  // an answer that does not say how leaves the point open
  const answer = new Map(f.answers.filter(a => filled(a.how)).map(a => [a.id, a])), without = open.filter(p => !answer.has(p.id))
  Object.assign(row, { files: [...new Set([...b.files, ...f.files])], head: f.head, unanswered: without.map(words), live: [...new Set([...live, ...f.live])], look_at: f.look_at, questions: [...b.questions, ...f.questions],
    rejected: open.filter(p => answer.has(p.id) && answer.get(p.id).answer === 'rejected').map(p => ({ what: words(p), why: answer.get(p.id).how })) })
  // the script decides what is finished, from the rows and not from the word ready
  const wrong = f.status === 'blocked' ? f.why || 'blocked without a reason' : gateSays(f, u.gate) || (without.length ? 'open points without an answer: ' + row.unanswered.join('; ') : '')
  if (wrong) return blocked(wrong)
  // a repair is usually wrong against code it does not show, so a risky change is read once more as a whole
  if (u.risky && (f.files.length || f.answers.some(a => a.answer === 'fixed'))) {
    const last = await readChange(u.key + ':final', head(u) + 'This change was reviewed and then repaired. Read all of it against the base as it stands at commit ' + f.head + ', not only the repairs: what do they break in code, data or the order of a deploy outside the diff?' + left
      + (row.rejected.length ? '\nRaised before and rejected, to be raised again only when the reason is wrong: ' + JSON.stringify(row.rejected) : ''), false)
    const still = pointsOf(last.answers, last.lost ? [] : points(u)).filter(p => !isNit(p))
    Object.assign(row, { found: row.found + still.length, unanswered: still.map(words), live: [...new Set([...row.live, ...liveOf(last.answers, points(u))])] })
    if (last.lost) return blocked('the last reading after the repairs: ' + last.lost + ', so nothing was pushed')
    if (still.length) return blocked('the last reading after the repairs found: ' + row.unanswered.join('; '))
  }
  if (stopOf(u) === 'local') return { ...row, status: 'local_ready', why: '' }
  const p = await push(u.key, head(u), f.head, 'Then open one pull request into the base with the text in ' + note(u) + ', its first line is the title; when this branch has one already, update that. pr_url is its link.')
  return { ...row, pr: p.pr, status: p.why ? 'blocked' : 'pr_open', why: p.why }
}

// a free writer takes the next unit, so a slow one holds up nobody
const rows = A.units.map(u => ({ key: u.key, repo: repoOf(u), worktree: tree(u), files: [], touches: [], status: 'blocked', why: 'it never ran' }))
let next = 0
await parallel(Array.from({ length: Math.min(Math.max(1, A.writers || 4), A.units.length) }, () => async () => {
  while (next < A.units.length) {
    const i = next++
    try { rows[i] = await unit(A.units[i]) } catch (e) { rows[i].why = 'the run of this unit failed: ' + String((e && e.message) || e) }
    log(rows[i].key + ': ' + rows[i].status + ' ' + (rows[i].pr || rows[i].why).slice(0, 160))
  }
}))

// what two units both changed, or both gave a new behaviour
const claims = rows.flatMap(({ key, repo, files, touches }) => [...new Set([...files.map(f => repo + '/' + f), ...touches])].map(what => ({ what, key })))
const overlaps = [...new Set(claims.map(c => c.what))].map(what => [what, claims.filter(c => c.what === what).map(c => c.key)]).filter(([, who]) => who.length > 1).map(([what, who]) => what + ': ' + who.join(', '))
const finished = r => ['pr_open', 'local_ready'].includes(r.status)
return { done: rows.filter(finished), not_done: rows.filter(r => !finished(r)), overlaps }
