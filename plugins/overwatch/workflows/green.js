export const meta = {
  name: 'green',
  description: "Brings the owner's own pull requests back to green: takes the base in, tells red checks this change caused from those that were red before, repairs, checks the repair, pushes once. Also joins finished branches",
  whenToUse: 'A pull request of the owner has a conflict, a red check or fell out of the merge queue, or finished branches have to become one branch.',
  phases: [{ title: 'Sort' }, { title: 'Repair' }, { title: 'Check' }, { title: 'Push' }],
}

// args, an object:
//   ask                the words of the owner
//   prs: [{            1 to 6
//     key, repo, worktree,   a name of its own; absolute paths; the worktree has the branch checked out
//     pr | join: [],   the number of the pull request; or the branches to join, in this order. Both are fine
//     base?,           default the default branch of the remote
//     gate?: [] }]     commands on top of the gate of the repository
//   known_red?: []     checks the owner knows to be red for everybody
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
if (!filled(A.ask) || !Array.isArray(A.prs) || ![1, 2, 3, 4, 5, 6].includes(A.prs.length)) refuse('green takes an object {ask, prs} with one to six entries, not words: tell the session which pull requests and it fills this in with the skill overwatch:work')
for (const p of A.prs) {
  if (![p.key, p.repo, p.worktree].every(filled)) refuse('entry ' + (p.key || '?') + ' needs key, repo and worktree')
  if (!p.pr && !(p.join || []).length) refuse(p.key + ' names neither a pull request nor branches to join')
}
for (const k of ['key', 'worktree']) if (new Set(A.prs.map(p => p[k])).size < A.prs.length) refuse('two entries share a ' + k)
const baseOf = x => x.base || 'the default branch of the remote (git remote show origin names it)'
const known = A.known_red || []
const head = p => quoted(A) + (p.pr ? 'Pull request ' + p.pr : 'A joining branch') + ' of ' + p.repo + ', worktree ' + p.worktree + ', base ' + baseOf(p) + '.\n'

const SORTED = shape({
  own: { ...yesno, description: 'the author is the account gh is signed in with' }, open: yesno, conflict: yesno, must_update: { ...yesno, description: 'GitHub refuses the merge until the base is taken in' },
  left_queue: { ...string, description: 'reason for which the merge queue dropped it, empty when that did not happen' }, passed: { ...strings, description: 'names of the checks that passed or were skipped' },
  others: many({ check: string, state: oneOf('caused', 'red_before', 'running'), proof: { ...string, description: 'for red_before the link that shows it' }, cause: string }),
})
const sort = (p, word, more) => start(word + ':' + p.key, 'Sort', 'sonnet', SORTED, head(p) + 'Say what stands between this pull request and its merge. Change nothing.\n'
  + '1. gh pr view: author, state, merge state. Does it conflict with the base?\n'
  + '2. If the merge queue dropped it, open the last merge_group run it was part of. left_queue gets the reason, and a check that failed in that run is listed like any other.\n'
  + '3. gh pr checks: every check goes into passed or into others. Read the log of each red one. caused: the change is to blame. red_before: the identical failure shows up without this change, in the latest run of the base or in two other pull requests, and proof links to it. running: unfinished, do not wait for it.\n'
  + 'Red for everybody, says the owner: ' + (known.join(', ') || 'nothing named') + more)
const unproven = s => s.others.filter(c => c.state === 'red_before' && !known.includes(c.check) && !/^https?:\/\//.test(c.proof.trim()))
const REPAIRED = shape({ status: oneOf('ready', 'nothing_to_do', 'blocked'), why: string, commits: strings, conflicts: many({ file: string, how: string }), weakened: { ...strings, description: 'tests, limits, baselines and suppressions you touched' }, head: string, gate: GATE_ROWS })
const CHECKED = shape({ ok: yesno, read: strings, problems: strings })

const entry = async p => {
  const join = p.join || [], row = { key: p.key, checks: [] }, blocked = why => ({ ...row, status: 'blocked', why })
  let reasons = []
  if (p.pr) {
    let s = await sort(p, 'sort', '')
    // nothing read is not nothing red, and red before needs a link
    const doubt = !s ? '' : unproven(s).length ? 'called red before without a link that shows it: ' + unproven(s).map(c => c.check).join(', ') : !s.passed.length && !s.others.length ? 'no check was read; right after a push there may be none yet, and a call that failed shows none either' : ''
    if (!s || doubt) s = await sort(p, 'sort-again', doubt && '\nA first look was not enough: ' + doubt + '. Look again.')
    if (!s) return blocked('the sorting agent died')
    row.checks = s.others
    if (!s.own) return blocked('this pull request belongs to somebody else')
    if (!s.open) return blocked('this pull request is not open')
    if (unproven(s).length) return blocked('called red before without a link that shows it: ' + unproven(s).map(c => c.check).join(', '))
    reasons = [...(s.conflict ? ['it conflicts with the base'] : []), ...(s.must_update ? ['the base has to be taken in'] : []), ...s.others.filter(c => c.state === 'caused').map(c => c.check + ' is red: ' + c.cause), ...(filled(s.left_queue) ? ['it left the merge queue: ' + s.left_queue] : [])]
    if (!reasons.length && !join.length) {
      if (!s.passed.length && !s.others.length) return blocked('no check was read')
      return { ...row, status: s.others.find(c => c.state === 'running') ? 'still_running' : 'nothing_to_do', why: 'nothing here needs a repair of this change' }
    }
  }
  const f = await start('repair:' + p.key, 'Repair', 'opus', REPAIRED, head(p) + 'Check first that the worktree has the right branch and nothing uncommitted, otherwise return blocked.\n'
    + (join.length ? 'Join in this order, one merge commit per branch: ' + join.join(', ') + '. The base comes last. Green parts do not make a green whole. In the result look for a case that is now handled twice, for functions that lost their last caller, and for totals the repository limits (warnings, unused code, sizes), and measure those totals here.\n' : 'Merge the base into the branch, never rebase.\n')
    + 'A conflict is two intentions: read both commits and let both survive. Dropping a side needs a reason, which goes into how.\n' + (reasons.length ? 'Then repair what stands in the way: ' + reasons.join('; ') + '\n' : '')
    + gateText(p.gate) + '\ncommits lists every new commit, the merges too. Do not push.')
  if (!f) return blocked('the repairing agent died, the worktree may hold half a merge')
  if (f.status === 'blocked') return blocked(f.why || 'blocked without a reason')
  const only_queue = reasons.every(r => r.startsWith('it left the merge queue'))
  if (f.status === 'nothing_to_do' && only_queue) return { ...row, status: 'nothing_to_do', why: f.why }
  if (f.status === 'nothing_to_do' || !f.commits.length) return blocked('the first look found: ' + (reasons.join('; ') || 'branches to join') + '. The repair names no commit: ' + f.why)
  const red = gateSays(f, p.gate)
  if (red) return blocked('nothing was pushed, ' + red)
  const c = await start('check:' + p.key, 'Check', 'opus', CHECKED, head(p) + 'This branch was just merged and repaired and waits for your word before the push. Look only. ok means all of this is true: every merge kept both sides (git show --remerge-diff shows what was chosen by hand), the diff against the base holds no foreign work, the repair reaches the cause, and tests, baselines, limits and suppressions are as strict as before. Put opened files into read, and anything that is not true into problems.\n' + JSON.stringify(f), { effort: 'high' })
  const passed = !!c && c.ok && c.read.length > 0 && !c.problems.length
  if (!passed) return blocked('nothing was pushed, ' + (!c ? 'the checking agent died' : c.problems.length ? 'the check found: ' + c.problems.join('; ') : c.ok ? 'the checking agent opened nothing' : 'the check said no without a reason'))
  const out = await push(p.key, head(p), f.head, '')
  return { ...row, status: out.why ? 'blocked' : 'pushed', why: out.why || 'CI runs on it now, nobody has seen it green yet', head: out.head, conflicts: f.conflicts, weakened: f.weakened, gate: f.gate.map(g => g.cmd + ': exit ' + g.exit) }
}
const rows = (await parallel(A.prs.map(p => () => entry(p)))).map((r, i) => r || { checks: [], status: 'blocked', why: 'this entry broke down half way', key: A.prs[i].key })
rows.forEach(({ key, status, why }) => log(key + ': ' + status + ', ' + why.slice(0, 160)))
const old = rows.flatMap(r => r.checks).filter(c => c.state === 'red_before')
return { rows, red_for_everybody: [...new Set(old.map(c => c.check + ': ' + (c.proof || 'named by the owner')))] }
