export const meta = {
  name: 'review',
  description: 'Fresh reviewers for changes before they merge: one each, two for a risky one, a corrector for long lists, and a look at how the changes affect each other. Also walks screens. Typed alone it reads the branch you are on',
  whenToUse: 'A change of more than 200 lines or with risk is about to merge, several changes are about to merge together, or a screen needs an honest look. Documents, tests and CI alone do not need it.',
  phases: [{ title: 'Review' }, { title: 'Correct' }, { title: 'Screens' }, { title: 'Between' }],
}

// args: nothing reads the branch of the current checkout, numbers are pull requests of it, other words name the change. Or an object:
//   ask                the words of the owner
//   changes: [{        up to 15
//     key, repo,       a name of its own; absolute path of the checkout
//     worktree | branch | pr | range,   where the change is; a range is two commits, a1b2c3d..e4f5a6b
//     base?,           default the default branch of the remote
//     intent,          what it should do, in one or two sentences
//     acceptance?: [], points that must hold
//     risky? }]        over 600 lines, migration, access, delete, lock, money or messages going out, a store release, the interface of another service: two reviewers
//   screens?: [{       up to 6
//     key, url, how,   where it runs; how to get in, in words
//     look_at,         what changed, or a list of steps, or "advise" plus the complaint of the owner
//     shared? }]       true for a site with other users: the fence goes up, nothing may change
//   known?: []         findings nobody needs to hear again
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

const baseOf = x => x.base || 'the default branch of the remote (git remote show origin names it)'
const HERE = 'the current directory'
const typed = words => /^[#\d\s,]*\d[#\d\s,]*$/.test(words)
  ? { ask: 'review ' + words, changes: [...new Set(words.match(/\d+/g))].map(n => ({ key: '#' + n, repo: HERE, pr: n, intent: 'whatever its description promises' })) }
  : { ask: words || 'review my branch', changes: [{ key: 'asked', repo: HERE, words: true, intent: 'whatever its commits and its pull request promise' }] }
const bare = typeof given === 'string' || !Object.keys(given).length
const A = bare ? typed(typeof given === 'string' ? given : '') : given
const changes = A.changes || [], screens = A.screens || []
if (!filled(A.ask) || !(changes.length + screens.length)) refuse('review needs {ask, changes} or {ask, screens}: the skill overwatch:work shows them')
if (changes.length > 15 || screens.length > 6) refuse('review takes 15 changes and 6 screens, start it again for the rest')
for (const c of changes) {
  for (const k of ['key', 'repo', 'intent']) if (!filled(c[k])) refuse('change ' + (c.key || '?') + ' has no ' + k)
  if (!c.words && !c.worktree && !c.branch && !c.pr && !c.range) refuse('change ' + c.key + ' needs a worktree, a branch, a pr or a range')
}
for (const s of screens) if (![s.key, s.url, s.how, s.look_at].every(filled)) refuse('screen ' + (s.key || '?') + ' needs key, url, how and look_at')
const keys = [...changes, ...screens].map(x => x.key), twice = keys.find((k, i) => keys.indexOf(k) !== i)
if (twice) refuse('two entries have the key ' + twice)

const place = c => (c.words ? 'the change those words name. When they name none, the work in ' + HERE + ', both committed after the base and still uncommitted'
  : c.worktree ? 'the worktree ' + c.worktree + ', uncommitted files included' : c.pr ? 'pull request ' + c.pr + ' of ' + c.repo : c.branch ? 'the branch ' + c.branch + ' of ' + c.repo
  : 'the commits ' + c.range + ' of ' + c.repo + ', every file read as of the last of them') + '. Base: ' + baseOf(c)
const head = c => quoted(A) + 'Change ' + c.key + ': ' + place(c) + '.\nIt should: ' + c.intent + '\n' + ((c.acceptance || []).length ? 'Acceptance points: ' + numbered(c.acceptance) + '\n' : '')
  + ((A.known || []).length ? 'Known already, do not repeat: ' + A.known.join('; ') + '\n' : '')

const FINDING = REVIEW.properties.findings.items.properties
const SORTED = shape({
  stands: many({ ids: { ...strings, description: 'the points this one stands for; empty for one you add' }, lowered: { ...string, description: 'why it is less severe than a point it stands for; left out when it is not' }, ...FINDING }, 'lowered'),
  refuted: many({ id: string, by: { ...string, description: 'the line that refutes it' } }),
})
const change = async c => {
  const { answers, lost } = await readChange(c.key, head(c), c.risky)
  if (!answers.length) return { key: c.key, open: [], verdict: 'not_reviewed', why: lost }
  const points = pointsOf(answers, lost ? [] : c.acceptance || [])
  let left = points, refuted = [], lowered = []
  // much to sort, two voices, or something nobody reread: one more agent opens the code behind each point
  if (points.filter(p => !isNit(p)).length >= 4 || answers.length > 1 && points.length > 1 || points.some(p => !p.kind && !isNit(p) && !filled(p.quote))) {
    const s = await start('correct:' + c.key, 'Correct', 'opus', SORTED, head(c) + 'Sort these review points. Visit the code of every one. Several may be one defect: join them. Some are wrong: refute those with the line that shows it. Severity is how much a user or an operator suffers. Lower one only with a reason, in lowered; a critical point never becomes a nit, refute it or leave it. Repairs must be concrete. If the neighbouring lines hide one more defect, add it.\n'
      + 'Output: stands for the defects that are real, each with the ids it covers, and refuted for the wrong ones. Whatever you mention in neither list simply remains open.\n' + JSON.stringify(points), { effort: 'high' })
    if (s) {
      const by = new Map(s.refuted.filter(r => filled(r.by)).map(r => [r.id, r.by]))
      // less severe only with a reason; a nit never settles a critical finding, an uncovered path or an acceptance point
      const rank = p => ['nit', 'warning', 'critical'].indexOf(p.severity)
      const settles = (f, p) => f.ids.includes(p.id) && (rank(f) >= rank(p) || filled(f.lowered) && !(isNit(f) && (p.kind || p.severity === 'critical')))
      const settled = p => by.has(p.id) || s.stands.some(f => settles(f, p))
      lowered = points.filter(p => !by.has(p.id)).flatMap(p => s.stands.filter(f => settles(f, p) && rank(f) < rank(p)).map(f => ({ what: p.what, from: p.severity, to: f.severity, why: f.lowered })))
      left = [...s.stands.map(({ ids, lowered, ...f }) => ({ ...f, sure: f.sure && filled(f.quote) })), ...points.filter(p => !settled(p))]
      refuted = points.filter(p => by.has(p.id)).map(p => ({ what: p.what, by: by.get(p.id) }))
    }
  }
  const open = left.filter(p => !isNit(p)).map(({ id, kind, ...p }) => p), live = liveOf(answers, c.acceptance || [])
  const onlyLive = liveOf(answers.map(a => ({ ...a, live: [] })), c.acceptance || [])
  // computed from the open points: what the reviewer calls it does not count
  const verdict = lost ? 'not_reviewed' : open.length ? 'fix_first' : onlyLive.length || live.length && answers.some(a => a.verdict !== 'safe') ? 'needs_live' : 'safe'
  return { key: c.key, verdict, why: lost, summary: answers.map(a => a.summary).join(' '), open, nits: left.filter(isNit).map(p => p.file + ':' + p.line + ' ' + p.what), refuted, lowered, live,
    harmless_paths: answers.flatMap(a => a.paths).filter(p => !p.covered && !filled(p.harm)).map(p => p.rule + ' at ' + p.place), read: [...new Set(answers.flatMap(a => a.read))], touches: [...new Set(answers.flatMap(a => a.touches))] }
}

const SCREEN = shape({
  summary: string, walked: many({ place: string, saw: string, picture: { ...string, description: 'path of the picture you opened' } }), not_walked: many({ place: string, why: string }),
  findings: many({ severity: oneOf('critical', 'warning', 'nit'), sure: yesno, place: string, seen_in: { ...string, description: 'state, theme, width' }, what: string, should_be: string, steps: string, picture: string }),
  advice: many({ part: string, do: oneOf('keep', 'remove', 'merge', 'move', 'reword', 'add'), why: string }), questions: strings,
}, 'advice')
const screen = async s => {
  let r = null
  for (const again of ['', ':again']) {
    r = await start('screen:' + s.key + again, 'Screens', 'opus', SCREEN, quoted(A) + 'Screen ' + s.key + ': ' + s.url + '\nAccess: ' + s.how + '\nAssignment: ' + s.look_at
      + (s.shared ? '\nThis site has other users: sign in, put up the read-only fence, and only then open the first screen.' : ''), { agentType: 'overwatch:screen', effort: 'high' })
    if (r && r.walked.length + r.not_walked.length + r.findings.length) break
  }
  if (!r) return { key: s.key, verdict: 'not_walked', why: 'the agent died twice', findings: [], walked: [], not_walked: [{ place: s.url, why: 'the agent died' }], questions: [] }
  // a place without a picture was not walked, and a walk that names no place at all is said too
  const walked = r.walked.filter(w => filled(w.picture)), not_walked = [...r.not_walked, ...r.walked.filter(w => !filled(w.picture)).map(w => ({ place: w.place, why: 'no picture of it' }))]
  if (!walked.length && !not_walked.length) not_walked.push({ place: s.url, why: 'the agent named no place it walked' })
  return { key: s.key, verdict: r.findings.some(f => !isNit(f)) ? 'fix_first' : walked.length && !not_walked.length ? 'good' : 'not_walked', ...r, walked, not_walked }
}

// one browser at a time: this machine is shared
const walks = []
const [read] = await Promise.all([
  parallel(changes.map(c => async () => { const r = await change(c); log(r.key + ': ' + r.verdict + ', ' + r.open.length + ' open'); return r })),
  (async () => { for (const s of screens) { walks.push(await screen(s)); log(s.key + ': ' + walks.at(-1).verdict + ', ' + walks.at(-1).findings.length + ' findings') } })(),
])
const done = read.map((r, i) => r || { key: changes[i].key, verdict: 'not_reviewed', why: 'the run of this review failed', open: [] })

const seen = done.filter(r => r.read), met = new Map()
for (const r of seen) for (const f of r.read) { const id = changes.find(c => c.key === r.key).repo + ' ' + f; met.set(id, [...(met.get(id) || []), r.key]) }
const shared = [...met.entries()].flatMap(([name, who]) => who.length > 1 ? [name + ': ' + who.join(', ')] : [])
let between = null
if (seen.length > 1) {
  between = await start('between', 'Between', 'opus', shape({
    conflicts: many({ changes: strings, where: string, what: string, do: string }), same_cause: many({ changes: strings, cause: string, do: string }),
    elsewhere: many({ from: string, where: string, what: string }), order: strings, not_checked: strings,
  }), quoted(A) + 'Each of these changes was reviewed alone. Look only for what such a review cannot see, and open both diffs at the place before you claim it:\n'
    + '- conflicts: they meet at one spot (a function, a route, a table column, a setting, the number of a migration) or rely on contrary assumptions. Describe the state after both merges. Pull requests of other people on these files (gh pr list) belong here too, only to be known.\n'
    + '- same_cause: they repair one thing twice, or one takes away the reason for the other.\n- elsewhere: a defect found in one lives in a second place as well. Search the code for it.\n- order: which has to merge first, if it matters at all.\nFiles read for more than one change: ' + (shared.join('; ') || 'none') + '\n'
    + JSON.stringify(seen.map(r => ({ place: r.key + ', ' + place(changes.find(c => c.key === r.key)), touches: r.touches, summary: r.summary, open: r.open.map(p => (p.file ? p.file + ':' + p.line + ' ' : '') + p.what) }))), { effort: 'high' })
}
const count = (list, verdict) => list.filter(r => r.verdict === verdict).length
return {
  totals: { changes: done.length, safe: count(done, 'safe'), needs_live: count(done, 'needs_live'), fix_first: count(done, 'fix_first'), not_reviewed: count(done, 'not_reviewed'),
    open_points: done.reduce((n, r) => n + r.open.length, 0), screens: walks.length, screens_good: count(walks, 'good') },
  changes: done, screens: walks, between,
  // none of these is a pass
  not_covered: [...done.filter(r => r.verdict === 'not_reviewed').map(r => r.key + ': ' + r.why), ...walks.flatMap(w => w.not_walked.map(n => w.key + ': ' + n.place + ', ' + n.why)),
    ...(seen.length > 1 && !between ? ['the check between the changes died: run review again for them'] : between ? between.not_checked : [])],
}
