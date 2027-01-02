export const meta = {
  name: 'look',
  description: 'Judges wishes and defects, or answers a question, from the code: is it still real, is somebody on it, what causes it, how big is it, and a brief to build from',
  whenToUse: 'A pile of wishes or defects that nobody has decided on, or a question whose answer is spread over several files. One grep is quicker for a single fact.',
  phases: [{ title: 'Read' }, { title: 'Reread' }, { title: 'Answer' }],
}

// args: plain words are one question, bare numbers are GitHub issues of the current checkout. Or an object:
//   ask                the words of the owner
//   tasks: [{        up to 30, or 120 with depth scan
//     key, repo?,      a name of its own; the checkout it belongs to
//     text | file | issue,   what is wanted or wrong, in words; a file that says it; or a GitHub issue, number or link
//     hint? }]
//   questions: [{ label, q, where? }]    1 to 6, in place of tasks
//   depth?             plan (default) also writes a brief for each task worth building; scan only judges
//   dir                folder of this run, absolute; plan needs it
//   repos?             where the checkouts are; default the current directory
//   direction?         the goal of the moment, and what can wait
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

const HOW = 'nothing to look at: type a question, or pass {ask, dir, tasks} or {ask, questions}. The skill overwatch:work has examples'
const typed = words => /^[#\d\s,]*\d[#\d\s,]*$/.test(words)
  ? { ask: words, depth: 'scan', tasks: [...new Set(words.match(/\d+/g))].map(n => ({ key: '#' + n, issue: n })) }
  : { ask: words, questions: [{ label: 'asked', q: words }] }
const A = typeof given === 'string' && given ? typed(given) : given
const tasks = A.tasks || [], questions = A.questions || [], plan = (A.depth || 'plan') === 'plan'
if (!filled(A.ask) || !tasks.length === !questions.length) refuse(HOW)
if (!['plan', 'scan'].includes(A.depth || 'plan')) refuse('depth is plan or scan, not ' + A.depth)
if (questions.length > 6 || questions.some(q => !filled(q.label) || !filled(q.q))) refuse('look takes 1 to 6 questions, each with label and q')
if (tasks.length > (plan ? 30 : 120)) refuse(tasks.length + ' tasks: plan takes 30 and scan 120. Scan them all first, then plan the ones worth building')
if (tasks.length && plan && !filled(A.dir)) refuse('look writes briefs, so it needs dir; depth scan works without it')
for (const t of tasks) if (!filled(t.key) || !t.text && !t.file && !t.issue) refuse('task ' + (t.key || '?') + ' needs a key, and its text, a file or an issue')
if (new Set(tasks.map(t => t.key)).size < tasks.length) refuse('two tasks have the same key')

const HEAD = quoted(A) + 'The code is in ' + (A.repos || 'the current directory') + '. Fetch, then read it at the default branch of the remote. Change nothing: no edit in a repository, nothing on GitHub.\n'

if (questions.length) {
  const FOUND = shape({ answer: string, evidence: { ...strings, description: 'file:line and what it says' }, unknown: strings })
  const got = await parallel(questions.map(q => () => start('read:' + q.label, 'Read', questions.length > 1 ? 'sonnet' : 'opus', FOUND, HEAD
    + 'Answer from the code, its history and its documents: ' + q.q + (q.where ? '\nStart at ' + q.where : '') + '\nEvery claim needs a file and a line. What you could not establish goes into unknown.')))
  const facts = questions.map((q, i) => ({ label: q.label, q: q.q, ...got[i] })).filter(f => f.evidence && f.evidence.length)
  const not_covered = questions.filter(q => !facts.some(f => f.label === q.label)).map(q => q.label)
  const nobody = { answered: false, answer: '', proof: [], unknown: got.filter(Boolean).flatMap(g => g.unknown), recommend: '', findings: facts, not_covered }
  if (!facts.length) return { ...nobody, why: 'no reader came back with evidence' }
  const a = await start('answer', 'Answer', 'opus', shape({ answer: string, proof: strings, unknown: strings, recommend: string }), HEAD
    + 'Others read the places below. Open again every line the answer rests on, settle what contradicts, and give one answer in plain words, the lines that prove it, and what you recommend.\n' + JSON.stringify(facts), { effort: 'high' })
  if (!a || !filled(a.answer) || !a.proof.length) return { ...nobody, why: a ? 'the answer came without a proof: ' + a.answer : 'the last agent died, the findings are here' }
  return { answered: true, ...a, not_covered }
}

const TASKS = shape({ tasks: many({
  key: string, verdict: oneOf('build', 'build_part', 'already_fixed', 'in_flight', 'needs_decision', 'not_a_defect', 'outdated', 'duplicate'),
  shown_by: oneOf('reproduced', 'read_in_code', 'likely', 'not_found'), problem: { ...string, description: 'what goes wrong and for whom, in everyday words, two sentences at most' },
  cause: string, evidence: { ...strings, description: 'file:line, commit or pull request, and what it says' }, repo: string, owns: { ...strings, description: 'files a build would change, from the root of the repository' },
  acceptance: strings, direction: oneOf('in', 'parked', 'against', 'unclear'), size: oneOf('S', 'M', 'L'), risky: yesno, recommend: string, questions: strings, brief_file: string, corrected: string,
}, 'owns', 'acceptance', 'risky', 'questions', 'brief_file', 'corrected') })
const DIRECTION = 'What matters now: ' + (A.direction || 'not given. Take it from a roadmap or a milestone of the repository, and say unclear when there is none') + '\n'
const chunks = (list, n) => list.flatMap((x, i) => i % n ? [] : [list.slice(i, i + n)])

const judge = (group, label) => start(label, 'Read', plan ? 'opus' : 'sonnet', TASKS, HEAD + DIRECTION + 'Judge each task by what the code says, one row per task with its key as given.\n'
  + '1. Read the task: its text, its file, or the GitHub issue with its comments (gh issue view).\n'
  + '2. Is it done, or is somebody on it? Search the log of the default branch, the remote branches and the open and merged pull requests, for the symptom and for a number if it has one.\n'
  + '3. Locate the cause: file, line, function. Write a small test only if the code alone leaves a doubt.\n'
  + '4. Where else does this cause strike, and which other tasks come from it?\n'
  + '5. Size: S up to 200 changed lines, M up to 600, L above. risky: migration, access, delete, lock, money or messages going out, a store release, the interface of another service.\n'
  + (plan ? '6. For build and build_part write the brief to ' + A.dir + '/briefs/<key>.md, with - for each character of the key that is not a letter, a digit, a dot or a dash: problem, cause, what to change in which function, further paths to the same write, edge states, a test that is red today, numbered acceptance points, and what must be watched on a running system. Choices for the owner go into questions with your suggested answer.\n' : '')
  + 'Tasks: ' + JSON.stringify(group))

// a row without evidence is no judgment
const rows = new Map(), missing = () => tasks.filter(t => !rows.has(t.key))
const round = async word => {
  const got = await parallel(chunks(missing(), plan ? 3 : 12).map((g, i) => () => judge(g, word + ':' + (i + 1))))
  for (const r of got.filter(Boolean).flatMap(a => a.tasks)) if (missing().some(t => t.key === r.key) && r.evidence.length && filled(r.problem)) rows.set(r.key, r)
}
await round('read')
if (missing().length) { log(missing().length + ' tasks came back without a judgment, asking once more'); await round('again') }

// dropping a task on a wrong reading costs as much as building on one, so every row is read twice
const read_once = []
if (plan) await parallel(chunks([...rows.values()], 8).map((g, i) => async () => {
  const a = await start('reread:' + (i + 1), 'Reread', 'opus', TASKS, HEAD + DIRECTION + 'You are the second reader of these judgments and briefs. Go to the cited code yourself. Is the cause right, is a caller or path forgotten, does a fix exist already, is the size honest, do two tasks share a cause? Repair row and brief, and send back complete rows for the whole list. corrected holds your changes, or the word "stands".\n' + JSON.stringify(g), { effort: 'high' })
  for (const r of g) {
    const second = a && a.tasks.find(x => x.key === r.key && filled(x.corrected))
    if (!second) { read_once.push(r.key); continue }
    // what the second reader leaves empty stays as it was
    rows.set(r.key, { ...r, ...Object.fromEntries(Object.entries(second).filter(([, v]) => Array.isArray(v) ? v.length : v !== '')) })
  }
}))

const judged = tasks.map(t => rows.get(t.key)).filter(Boolean), build = judged.filter(r => r.verdict.startsWith('build')), files = new Map(), totals = {}
for (const r of judged) totals[r.verdict] = (totals[r.verdict] || 0) + 1
for (const r of build) for (const f of new Set(r.owns || [])) files.set(r.repo + '/' + f, [...(files.get(r.repo + '/' + f) || []), r.key])
const not_covered = missing().map(t => t.key)
log(judged.length + ' of ' + tasks.length + ' tasks judged: ' + (Object.entries(totals).map(([k, n]) => n + ' ' + k).join(', ') || 'none'))
return {
  totals, tasks: judged, questions: judged.flatMap(({ key, questions = [] }) => questions.length ? [{ key, questions }] : []),
  one_unit: [...files].filter(([, keys]) => keys.length > 1).map(([file, keys]) => file + ': ' + keys.join(', ')),
  without_brief: plan ? build.filter(r => !filled(r.brief_file)).map(r => r.key) : [], read_once, not_covered,
}
