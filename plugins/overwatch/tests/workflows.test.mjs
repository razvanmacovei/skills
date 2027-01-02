// Runs the workflow scripts with invented agents: no model, no network, no dependency.
//   node --test tests/workflows.test.mjs
import assert from 'node:assert/strict'
import * as fs from 'node:fs'
import { test } from 'node:test'

const at = path => new URL('../' + path, import.meta.url)
const read = path => fs.readFileSync(at(path), 'utf8')
const NAMES = ['look', 'ship', 'review', 'green', 'prove']
const source = name => read('workflows/' + name + '.js')

// ---------------------------------------------------------------- the stage

const Body = Object.getPrototypeOf(async () => {}).constructor
const load = name => new Body('agent', 'parallel', 'pipeline', 'phase', 'log', 'args', 'budget', source(name).replace(/^export /, ''))
// the real hooks hand back copies, so a script must not compare objects by identity
const copy = v => structuredClone(v ?? null)

// an invented answer that breaks the schema is a mistake of the test, and the scripts survive a throwing agent: so it is kept aside and thrown at the end
function misfit(schema, value, at) {
  const first = list => list.find(Boolean) || ''
  switch (schema.type) {
    case 'object':
      if (Object(value) !== value) return at + ' is no object'
      return first([...schema.required.filter(k => !(k in value) || value[k] === undefined).map(k => at + '.' + k + ' is missing'),
        ...Object.entries(value).map(([k, v]) => k in schema.properties ? v === undefined ? '' : misfit(schema.properties[k], v, at + '.' + k) : at + '.' + k + ' is unknown')])
    case 'array': return Array.isArray(value) ? first(value.map((v, i) => misfit(schema.items, v, at + '[' + i + ']'))) : at + ' is no list'
    case 'integer': return Number.isInteger(value) ? '' : at + ' is no whole number'
    default: return typeof value === schema.type && (!schema.enum || schema.enum.includes(value)) ? '' : at + ' is ' + value
  }
}

// answer(prompt, options) plays every agent: null or a throw is a dead one
async function run(name, args, answer) {
  const calls = [], logs = []
  let wrong = ''
  const agent = async (prompt, options = {}) => {
    calls.push({ prompt, ...options })
    const out = await answer(prompt, options)
    if (out) wrong ||= misfit(options.schema, out, options.label)
    return copy(out)
  }
  const safely = async work => { try { return copy(await work()) } catch { return null } }
  const parallel = thunks => Promise.all(thunks.map(safely))
  const pipeline = (items, ...stages) => parallel(items.map((item, i) => () => stages.reduce(async (before, stage) => stage(copy(await before), item, i), Promise.resolve(item))))
  const result = await load(name)(agent, parallel, pipeline, () => {}, m => logs.push(m), args, { total: null, remaining: () => Infinity, spent: () => 0 })
  assert.equal(wrong, '', 'the invented answer does not fit the schema')
  return { result, calls, logs }
}
const boom = () => { throw new Error('boom') }
const DEAD = [() => null, boom]
const refuses = async (name, args, why) => {
  let started = 0
  await assert.rejects(run(name, args, () => { started++; return null }), e => { assert.equal(e.constructor, Error, 'refused on purpose, not by a crash: ' + e); assert.match(e.message, why); return true })
  assert.equal(started, 0, 'an agent was started')
}
// parts maps a phase to an answer, or to a function that gives one
const play = parts => (p, o) => typeof parts[o.phase] === 'function' ? parts[o.phase](p, o) : parts[o.phase]
const series = (n, make) => [...Array(n).keys()].map(i => make('K' + i))
// counts how many agents are inside at the same time
const crowd = () => { let inside = 0; const c = { most: 0, pass: async () => { c.most = Math.max(c.most, ++inside); await new Promise(done => setTimeout(done, 2)); inside-- } }; return c }
const inPhase = (calls, phase) => calls.filter(c => c.phase === phase)

// ---------------------------------------------------------------- invented answers that pass

const finding = (over = {}) => ({ severity: 'warning', sure: true, file: 'a.ts', line: 1, quote: 'x = 1', what: 'w', reached: 'r', fix: 'f', ...over })
const nit = finding({ severity: 'nit' })
const reviewed = (over = {}) => ({ verdict: 'safe', summary: 's', read: ['a.ts'], findings: [], paths: [], acceptance: [], live: [], touches: [], ...over })
const change = (key, over = {}) => ({ key, repo: '/work/shop-api', worktree: '/wt/' + key, intent: 'i', ...over })
const between = { conflicts: [], same_cause: [], elsewhere: [], order: [], not_checked: [] }
const review = (changes, answer, more = {}) => run('review', { ask: 'x', changes, ...more }, typeof answer === 'function' ? answer : play({ Between: between, ...answer }))

const SHA = 'a1b2c3d4e5'
const gate = [{ cmd: 'npm test', exit: 0, tail: 'ok' }]
const unit = (key, over = {}) => ({ key, repo: '/work/shop-api', branch: 'feat/' + key, brief: 'b', ...over })
const idsIn = p => [...new Set([...p.split('\nNits')[0].matchAll(/"id":"(P\d+)"/g)].map(m => m[1]))]
const finished = (over = {}) => p => ({ status: 'ready', why: '', answers: idsIn(p).map(id => ({ id, answer: 'fixed', how: 'a test' })), head: SHA, gate, files: [], live: [], look_at: [], questions: [], ...over })
const pushed = (over = {}) => ({ pushed: true, head: SHA, pr_url: 'https://github.com/example/shop-api/pull/7', why: '', ...over })
const built = (over = {}) => ({ status: 'built', why: '', files: ['a.ts'], off_brief: [], questions: [], ...over })
const ship = (units, parts = {}, more = {}) => run('ship', { ask: 'x', dir: '/tmp/job', units, ...more }, play({ Build: (p, o) => built({ files: [o.label] }), Review: reviewed(), Finish: finished(), Push: pushed(), ...parts }))

const entry = (key, over = {}) => ({ key, repo: '/work/shop-api', worktree: '/wt/' + key, pr: 7, ...over })
const caused = { check: 'unit', state: 'caused', proof: '', cause: 'c' }
const before = proof => ({ check: 'scan', state: 'red_before', proof, cause: '' })
const sorted = (over = {}) => ({ own: true, open: true, conflict: false, must_update: false, left_queue: '', passed: ['lint'], others: [caused], ...over })
const repaired = (over = {}) => ({ status: 'ready', why: '', commits: ['c'], conflicts: [], weakened: [], head: SHA, gate, ...over })
const green = (prs, parts = {}, more = {}) => run('green', { ask: 'x', prs, ...more }, play({ Sort: sorted(), Repair: repaired(), Check: { ok: true, read: ['a.ts'], problems: [] }, Push: pushed({ pr_url: '' }), ...parts }))

const site = (over = {}) => ({ ask: 'x', dir: '/tmp/job', prefix: 'proof-', site: { name: 'shop staging', kind: 'staging', how: 'https://staging.example.com' },
  expect: [{ service: 'api', repo: '/work/shop-api', commit: 'a1b2c3d' }], checks: [{ key: 'P1', criterion: 'one' }, { key: 'P2', criterion: 'two', track: 'b' }], ...over })
const runs = (contains = 'yes', over = {}) => ({ service: 'api', commit: 'a1b2c3d', running: SHA, contains, how_read: 'GET /version', ...over })
const there = (rows = [runs()], over = {}) => ({ production: 'no', production_why: '', rows, ...over })
const tested = (key, result = 'pass', over = {}) => ({ key, result, did: 'd', saw: '409', at_utc: 't', evidence_file: 'f', ...over })
const asked = p => [...new Set([...p.split('\nResults')[0].matchAll(/"key":"(\w+)"/g)].map(m => m[1]))]
const allPass = p => ({ results: asked(p).map(k => tested(k)), defects: [], leftovers: [] })
const allSure = p => ({ verdicts: asked(p).map(key => ({ key, verdict: 'confirmed', why: 'saw it' })) })
const prove = (parts = {}, over = {}) => run('prove', site(over), play({ Deployed: there(), Test: allPass, Doubt: allSure, ...parts }))

const task = (key, over = {}) => ({ key, verdict: 'build', shown_by: 'read_in_code', problem: 'p', cause: 'c', evidence: ['a.ts:1'], repo: '/work/shop-api', direction: 'in', size: 'S', recommend: 'r', brief_file: key + '.md', ...over })
const look = (tasks, parts, more = {}) => run('look', { ask: 'x', dir: '/tmp/job', tasks, ...more }, play(parts))
const wish = (key, over = {}) => ({ key, text: 'it is slow', ...over })
const keysIn = p => [...new Set([...p.matchAll(/"key":"([^"]+)"/g)].map(m => m[1]))]
const judge = p => ({ tasks: keysIn(p).map(k => task(k)) })
const stands = p => ({ tasks: keysIn(p).map(k => task(k, { corrected: 'stands' })) })

// ---------------------------------------------------------------- all five

test('each script begins with a literal meta, declares its phases and uses nothing the runtime forbids', () => {
  for (const name of NAMES) {
    const text = source(name)
    load(name)
    assert.ok(text.startsWith('export const meta = {'), name)
    const [, literal] = text.match(/^export const meta = (\{\n[\s\S]*?\n\})\n/)
    const meta = new Function('return ' + literal)()
    assert.deepEqual([meta.name, Object.keys(meta).join()], [name, 'name,description,whenToUse,phases'])
    const used = new Set([...text.matchAll(/start\([^\n]*?, '([A-Z]\w+)', /g)].map(m => m[1]))
    assert.ok(used.size > 1, name)
    for (const p of used) assert.ok(meta.phases.some(x => x.title === p), name + ' does not declare ' + p)
    for (const bad of [/\bimport\b[^\n]*from/, /require\(/, /Date\.now/, /new Date\(/, /Math\.random/, /haiku/i]) assert.doesNotMatch(text, bad, name)
    assert.equal(text.match(/\bagent\(/g).length, 1, name + ': only start() calls agent(), it survives a throw')
  }
  assert.deepEqual(fs.readdirSync(at('workflows')).sort(), NAMES.map(n => n + '.js').sort())
})

test('the shared blocks are the same everywhere', () => {
  const block = (name, word) => source(name).split('// ---- ' + word + ':')[1].split('// ---- end of ' + word)[0]
  for (const name of NAMES) assert.equal(block(name, 'common'), block('look', 'common'), name)
  assert.equal(block('ship', 'points'), block('review', 'points'))
  assert.equal(block('ship', 'push'), block('green', 'push'))
})

test('every agent has a model, and none is told to wait for CI', async () => {
  const many = [finding(), finding(), finding(), finding()]
  const all = [
    await review([change('A', { risky: true }), change('B')], { Review: reviewed({ findings: many }), Correct: { stands: [], refuted: [] }, Screens: null }, { screens: [{ key: 'S', url: 'u', how: 'h', look_at: 'l' }] }),
    await ship([unit('A', { risky: true }), unit('B', { light: true })], { Review: reviewed({ findings: many }) }),
    await green([entry('A'), entry('J', { pr: undefined, join: ['origin/a'] })]), await prove(),
    await look([wish('A')], { Read: judge, Reread: stands }), await look([wish('A')], { Read: judge }, { depth: 'scan' }),
    await run('look', 'why?', play({ Read: { answer: 'a', evidence: ['a.ts:1'], unknown: [] }, Answer: { answer: 'a', proof: ['a.ts:1'], unknown: [], recommend: '' } })),
  ]
  for (const { calls } of all) for (const c of calls) {
    assert.ok(['opus', 'sonnet'].includes(c.model), c.label)
    assert.ok(c.label && c.phase && c.schema, 'label, phase and schema')
    assert.doesNotMatch(c.prompt.replace(/do not wait for (CI|it)/g, ''), /wait for (CI|the checks|it)|--watch|sleep/i, c.label)
    assert.doesNotMatch(c.prompt, /undefined|\[object/, c.label)
  }
  for (const p of ['Push', 'Sort', 'Deployed']) assert.ok(all.flatMap(a => inPhase(a.calls, p)).every(c => c.model === 'sonnet'), p)
  for (const p of ['Review', 'Correct', 'Between', 'Check', 'Doubt', 'Reread', 'Answer']) assert.ok(all.flatMap(a => inPhase(a.calls, p)).every(c => c.model === 'opus'), p)
})

test('a forgotten placeholder stops the start, code that only looks like one does not', async () => {
  for (const hole of ['__ASK__', '<ask>', '<dir>/x']) for (const [name, args] of [['look', { ask: hole, dir: '/d', tasks: [wish('A')] }], ['ship', { ask: 'x', dir: '/d', units: [unit('A', { brief: hole })] }],
    ['review', { ask: 'x', changes: [change('A', { intent: hole })] }], ['green', { ask: hole, prs: [entry('A')] }], ['prove', site({ ask: hole })]]) await refuses(name, args, /placeholder (__ASK__|<ask>|<dir>)/)
  const { result } = await ship([unit('A', { brief: 'see __init__.py, __DEV__ and the <button> of the form', owns: ['app/__init__.py'] })])
  assert.equal(result.done.length, 1)
})

test('arguments may come as JSON text; look and review take words too, the others ask for the object', async () => {
  assert.equal((await run('prove', JSON.stringify(site()), play({ Deployed: there(), Test: allPass, Doubt: allSure }))).result.verdict, 'PROVEN')
  for (const nothing of [undefined, '', '  ', {}]) {
    const { result, calls } = await run('review', nothing, () => reviewed())
    assert.equal(result.changes[0].verdict, 'safe')
    assert.match(calls[0].prompt, /review my branch[\s\S]*the work in the current directory, both committed[\s\S]*default branch of the remote/)
  }
  const words = await run('review', 'the voucher branch', () => reviewed())
  assert.match(words.calls[0].prompt, /word for word: "the voucher branch"/)
  const numbers = await run('review', '#41 42', play({ Review: reviewed(), Between: between }))
  assert.deepEqual(numbers.result.changes.map(c => c.key), ['#41', '#42'])
  assert.match(inPhase(numbers.calls, 'Review')[1].prompt, /pull request 42/)
  const question = await run('look', 'why is the list slow?', play({ Read: { answer: 'a', evidence: ['a.ts:1'], unknown: [] }, Answer: { answer: 'y', proof: ['a.ts:1'], unknown: [], recommend: '' } }))
  assert.deepEqual([question.result.answered, question.result.answer], [true, 'y'])
  const issues = await run('look', '#12 #15', play({ Read: judge }))
  assert.deepEqual(issues.result.tasks.map(t => t.key), ['#12', '#15'])
  for (const source of [{ text: 'it is slow' }, { file: '/tmp/a.md' }, { issue: 31 }]) assert.equal((await look([{ key: 'A', ...source }], { Read: judge }, { depth: 'scan' })).result.tasks.length, 1)
  await refuses('look', '', /nothing to look at/)
  for (const name of ['ship', 'green', 'prove']) await refuses(name, 'do the thing', /not words/)
})

test('what the skill work shows can be started as written', async () => {
  const examples = [...read('skills/work/workflows.md').matchAll(/```js\n([\s\S]*?)```/g)].flatMap(m => m[1].split(/\n(?=\{ name:)/))
  const names = new Set()
  for (const e of examples) {
    const input = new Function('dir', 'ask', 'return ' + e)('/tmp/job', 'build it'), name = input.name.split(':')[1]
    names.add(name)
    assert.ok((await run(name, input.args, () => null)).calls.length, e)
  }
  assert.deepEqual([...names].sort(), [...NAMES].sort())
})

// ---------------------------------------------------------------- look

test('look refuses a bad start', async () => {
  const t = series(31, wish), q = { label: 'a', q: 'b' }
  for (const args of [{ ask: 'x' }, { ask: 'x', dir: '/d', tasks: [wish('A')], questions: [q] }, { ask: 'x', dir: '/d', tasks: [{ key: 'A' }] }, { ask: 'x', dir: '/d', tasks: [wish('A'), wish('A')] },
    { ask: 'x', dir: '/d', tasks: t }, { ask: 'x', tasks: [wish('A')] }, { ask: 'x', dir: '/d', depth: 'deep', tasks: [wish('A')] }, { ask: 'x', questions: Array(7).fill(q) }]) await refuses('look', args, /./)
})

test('look: a task that is lost, or judged without evidence, is asked once more and then named', async () => {
  const { result, calls } = await look([wish('A'), wish('B'), wish('C')], { Read: p => ({ tasks: [...(keysIn(p).includes('A') ? [task('A')] : []), task('B', { evidence: [] }), task('NEW')] }) }, { depth: 'scan' })
  assert.deepEqual([result.tasks.map(t => t.key), result.not_covered, calls.length], [['A'], ['B', 'C'], 2])
  assert.deepEqual(result.totals, { build: 1 })
  for (const dead of DEAD) assert.deepEqual((await look([wish('A')], { Read: dead })).result.not_covered, ['A'])
})

test('look: the second reader corrects what it names, and a missing one is said', async () => {
  const first = p => ({ tasks: [task('A', { questions: ['which?'], owns: ['a.ts'] }), task('B', { owns: ['a.ts'], brief_file: '' }), task('C', { verdict: 'outdated', brief_file: '' })].filter(t => keysIn(p).includes(t.key)) })
  const go = Reread => look([wish('A'), wish('B'), wish('C')], { Read: first, Reread })
  const { result } = await go({ tasks: [task('A', { size: 'L', corrected: 'the size', questions: [], brief_file: '' }), task('C', { verdict: 'build', corrected: 'still there', brief_file: '' })] })
  assert.deepEqual([result.tasks[0].size, result.tasks[0].brief_file, result.questions[0].questions], ['L', 'A.md', ['which?']])
  assert.equal(result.tasks[2].verdict, 'build')
  assert.deepEqual([result.read_once, result.without_brief, result.one_unit], [['B'], ['B', 'C'], ['/work/shop-api/a.ts: A, B']])
  for (const dead of DEAD) assert.deepEqual((await go(dead)).result.read_once, ['A', 'B', 'C'])
})

test('look: a question without a proof is not answered, and the findings stay', async () => {
  const args = { ask: 'x', questions: [{ label: 'a', q: '1' }, { label: 'b', q: '2' }] }
  const go = (Answer, evidence = ['a.ts:1']) => run('look', args, play({ Read: (p, o) => o.label === 'read:a' ? null : { answer: 'x', evidence, unknown: ['u'] }, Answer }))
  const good = await go({ answer: 'y', proof: ['a.ts:1'], unknown: [], recommend: 'z' })
  assert.deepEqual([good.result.answered, good.result.not_covered], [true, ['a']])
  for (const bad of [{ answer: 'y', proof: [], unknown: [], recommend: '' }, { answer: ' ', proof: ['a'], unknown: [], recommend: '' }, ...DEAD]) {
    const { result } = await go(bad)
    assert.deepEqual([result.answered, result.findings.length], [false, 1])
  }
  const none = await go(boom, [])
  assert.deepEqual([none.result.answered, none.result.not_covered, none.calls.length], [false, ['a', 'b'], 2])
})

// ---------------------------------------------------------------- review

const verdictOf = async (over, more = {}) => (await review([change('A', more)], { Review: reviewed(over) })).result.changes[0]

test('review refuses a bad start', async () => {
  const s = { key: 'S', url: 'u', how: 'h', look_at: 'l' }
  for (const args of [{ ask: 'x', changes: [] }, { ask: 'x', changes: [{ key: 'A', repo: '/r', intent: 'i' }] }, { ask: 'x', changes: [change('A'), change('A')] }, { ask: 'x', changes: [change('S')], screens: [s] },
    { ask: 'x', changes: series(16, change) }, { ask: 'x', screens: [{ ...s, how: '' }] }]) await refuses('review', args, /./)
})

test('review: open points make the verdict, whatever the reviewer calls it', async () => {
  const cases = [[{ findings: [finding()] }, 'fix_first'], [{ findings: [finding({ severity: 'critical' })] }, 'fix_first'], [{ verdict: 'fix_first', findings: [nit] }, 'safe'], [{ verdict: 'needs_live', live: ['run it'] }, 'needs_live'],
    [{ live: ['have a look'] }, 'safe'], [{ paths: [{ rule: 'r', place: 'copy.ts:3', covered: false, harm: 'sold twice' }] }, 'fix_first'],
    [{ paths: [{ rule: 'r', place: 'a_test.ts:3', covered: false, harm: '' }, { rule: 'r', place: 'b', covered: true, harm: 'h' }] }, 'safe']]
  for (const [over, verdict] of cases) assert.equal((await verdictOf(over)).verdict, verdict, JSON.stringify(over))
  assert.match((await verdictOf(cases[5][0])).open[0].what, /copy\.ts:3/)
  assert.deepEqual((await verdictOf(cases[6][0])).harmless_paths, ['r at a_test.ts:3'])
})

test('review: an acceptance point nobody answered, or answered without a proof, is open', async () => {
  const point = acceptance => verdictOf({ acceptance }, { acceptance: ['one', 'two'] })
  const yes = n => ({ n, holds: 'yes', proof: 'a_test.ts:4' })
  assert.equal((await point([yes(1), yes(2)])).verdict, 'safe')
  assert.match((await point([yes(1)])).open[0].what, /nobody showed that it holds: two/)
  assert.equal((await point([yes(1), { ...yes(2), proof: '' }])).verdict, 'fix_first')
  assert.match((await point([yes(1), yes(2), { n: 2, holds: 'no', proof: 'b.ts:9' }])).open[0].what, /does not hold: two/)
  const stray = await verdictOf({ verdict: 'fix_first', acceptance: [{ n: 1, holds: 'no', proof: 'b.ts:9' }] })
  assert.deepEqual([stray.verdict, stray.open.length], ['fix_first', 1], 'a no without a list')
  const live = await point([yes(1), { n: 2, holds: 'only_live', proof: '' }])
  assert.deepEqual([live.verdict, live.live], ['needs_live', ['two']])
})

test('review: a reviewer that dies, opens nothing or names nothing is asked again, then not_reviewed', async () => {
  for (const bad of [...DEAD, reviewed({ read: [] }), reviewed({ verdict: 'fix_first', summary: 'it is broken' })]) {
    const { result, calls } = await review([change('A')], { Review: bad })
    assert.deepEqual([result.changes[0].verdict, calls.length, result.totals.safe, result.not_covered.length], ['not_reviewed', 2, 0, 1])
    const second = await review([change('A')], { Review: (p, o) => o.label.endsWith(':again') ? reviewed() : typeof bad === 'function' ? bad() : bad })
    assert.equal(second.result.changes[0].verdict, 'safe')
  }
})

test('review: a risky change gets two reviewers, and half of them is no review', async () => {
  const whole = await review([change('A', { risky: true })], { Review: reviewed() })
  assert.deepEqual([whole.calls.length, whole.result.changes[0].verdict], [2, 'safe'])
  assert.notEqual(whole.calls[0].prompt, whole.calls[1].prompt)
  for (const half of ['review:A', 'review:A:2']) {
    const { result } = await review([change('A', { risky: true })], { Review: (p, o) => o.label.replace(':again', '') === half ? null : reviewed({ findings: [finding()] }) })
    assert.deepEqual([result.changes[0].verdict, result.changes[0].open.length], ['not_reviewed', 1])
  }
})

test('review: the corrector settles what it names with a reason, everything else stays open', async () => {
  const four = reviewed({ findings: [1, 2, 3, 4].map(line => finding({ line })), paths: [{ rule: 'r', place: 'p', covered: false, harm: 'h' }] })
  const go = async Correct => (await review([change('A')], { Review: four, Correct })).result.changes[0]
  const stand = (severity, ...ids) => ({ ids, ...finding({ severity }) }), by = (...ids) => ids.map(id => ({ id, by: 'b.ts:9' }))
  for (const dead of [...DEAD, { stands: [], refuted: [] }]) assert.equal((await go(dead)).open.length, 5)
  assert.equal((await go({ stands: [], refuted: [{ id: 'P1', by: ' ' }, ...by('P2', 'P3', 'P4', 'P5')] })).open.length, 1)
  const joined = await go({ stands: [stand('critical', 'P1', 'P2', 'P5')], refuted: by('P3', 'P4') })
  assert.deepEqual([joined.open.length, joined.refuted.length, joined.open[0].ids], [1, 2, undefined])
  assert.equal((await go({ stands: [], refuted: by('P1', 'P2', 'P3', 'P4', 'P5') })).verdict, 'safe')
  const soft = lowered => go({ stands: [{ ...stand('nit', 'P1', 'P2', 'P3', 'P4', 'P5'), lowered }], refuted: [] })
  const said = await soft('only in a log')
  assert.deepEqual([said.verdict, said.open.length, said.lowered.length], ['fix_first', 1, 4], 'a nit settles warnings, not a path')
  assert.deepEqual(said.lowered[0], { what: 'w', from: 'warning', to: 'nit', why: 'only in a log' })
  assert.deepEqual([(await soft(' ')).open.length, (await soft(' ')).lowered], [5, []], 'a nit without a reason settles nothing')
})

test('review: a critical finding never becomes a nit, and a smaller one is said', async () => {
  const two = reviewed({ findings: [finding({ severity: 'critical' })] })
  const go = async (severity, lowered) => (await review([change('A', { risky: true })], { Review: two, Correct: { stands: [{ ids: ['P1', 'P2'], lowered, ...finding({ severity }) }], refuted: [] } })).result.changes[0]
  const hidden = await go('nit', 'it is rare')
  assert.deepEqual([hidden.verdict, hidden.open.map(p => p.severity), hidden.lowered], ['fix_first', ['critical', 'critical'], []])
  assert.deepEqual([(await go('warning')).open.filter(p => p.severity === 'critical').length, (await go('warning')).lowered], [2, []], 'no reason, no smaller')
  const less = await go('warning', 'it is rare')
  assert.deepEqual([less.verdict, less.open.map(p => p.severity), less.open[0].lowered, less.lowered.length], ['fix_first', ['warning'], undefined, 2])
})

test('review: a finding nobody reread goes to the corrector, and is never called sure', async () => {
  const { result, calls } = await review([change('A')], { Review: reviewed({ findings: [finding({ quote: '' })] }), Correct: null })
  assert.equal(inPhase(calls, 'Correct').length, 1)
  assert.equal(result.changes[0].open[0].sure, false)
  assert.equal(inPhase((await review([change('A')], { Review: reviewed({ findings: [finding()] }) })).calls, 'Correct').length, 0)
})

test('review: the check between changes runs for two or more, and its death is named', async () => {
  const two = [change('A'), change('B')]
  assert.equal((await review(two.slice(1), { Review: reviewed() })).calls.length, 1)
  const good = await review(two, { Review: reviewed({ read: ['toString', 'constructor'] }), Between: { ...between, not_checked: ['shop-ui'] } })
  assert.match(inPhase(good.calls, 'Between')[0].prompt, /constructor: A, B/)
  assert.deepEqual(good.result.not_covered, ['shop-ui'])
  for (const dead of DEAD) assert.match((await review(two, { Review: reviewed(), Between: dead })).result.not_covered[0], /between the changes died/)
})

test('review walks screens one at a time, and without a picture nothing was walked', async () => {
  const walked = [{ place: 'list', saw: 's', picture: '/tmp/1.png' }], seen = { summary: '', walked, not_walked: [], findings: [], questions: [] }
  const flaw = { severity: 'warning', sure: true, place: 'p', seen_in: 's', what: 'w', should_be: 'b', steps: 's', picture: '1.png' }
  const say = { S1: seen, S2: { ...seen, findings: [flaw] }, S3: null, S4: { ...seen, walked: [{ ...walked[0], picture: '' }] }, S5: { ...seen, not_walked: [{ place: 'x', why: 'y' }] }, S6: { ...seen, walked: [] } }
  const busy = crowd(), wanted = Object.keys(say).map(key => ({ key, shared: key === 'S2', look_at: 'l', how: 'h', url: 'u' }))
  const { result, calls } = await run('review', { screens: wanted, ask: 'x' }, async (p, o) => { await busy.pass(); return say[o.label.slice(7, 9)] })
  assert.equal(busy.most, 1)
  assert.deepEqual(result.screens.map(s => s.verdict), ['good', 'fix_first', 'not_walked', 'not_walked', 'not_walked', 'not_walked'])
  assert.equal(result.totals.screens_good, 1)
  assert.deepEqual([result.screens[3].walked, result.screens[3].not_walked.length], [[], 1])
  assert.deepEqual(result.not_covered.map(line => line.slice(0, 2)), ['S3', 'S4', 'S5', 'S6'])
  assert.ok(calls.every(c => c.agentType === 'overwatch:screen'))
  assert.deepEqual(calls.filter(c => /read-only fence/.test(c.prompt)).map(c => c.label), ['screen:S2'])
})

// ---------------------------------------------------------------- ship

test('ship refuses a bad start, and two units that own one file', async () => {
  const pair = (a, b) => [unit('A', a), unit('B', b)]
  for (const [units, why] of [[[], /takes an object/], [[unit('A', { brief: '' })], /no brief/], [series(13, unit), /takes 12/], [[unit('A'), unit('A', { branch: 'z' })], /share the key/], [pair({}, { branch: 'feat/A' }), /share the branch/],
    [pair({ worktree: '/w' }, { worktree: '/w' }), /share the worktree/], [pair({ owns: ['a.ts'] }, { owns: ['./a.ts'] }), /both own/], [pair({ owns: ['src/'] }, { owns: ['src/a.ts'] }), /both own/], [pair({ owns: ['src/a.ts'] }, { owns: ['src/'] }), /both own/], [[unit('A', { branch: 'main' })], /directly on main/], [[unit('A', { stop: 'Local' })], /stop is pr or local/],
    [[unit('A', { branch: 'develop', base: 'origin/develop' })], /directly on develop/]]) await refuses('ship', { ask: 'x', dir: '/d', units }, why)
  assert.equal((await ship(pair({ owns: ['src/a.ts'] }, { owns: ['src/a.tsx'] }))).result.done.length, 2)
  assert.equal((await ship(pair({ owns: ['a.ts'] }, { owns: ['a.ts'], repo: '/work/shop-ui' }))).result.done.length, 2)
})

test('ship: twelve units, four stages each, never more writers than asked', async () => {
  const busy = crowd(), Build = async (p, o) => { await busy.pass(); return built({ files: [o.label] }) }
  const { result, calls } = await ship(series(12, unit), { Build }, { writers: 3 })
  assert.deepEqual([result.done.length, result.not_done.length, calls.length, busy.most, result.overlaps], [12, 0, 48, 3, []])
  assert.match(result.done[0].pr, /pull\/7/)
})

test('ship pushes nothing when the build or the review did not happen', async () => {
  const cases = [[{ Build: null }, 'blocked'], [{ Build: boom }, 'blocked'], [{ Build: built({ files: [] }) }, 'blocked'], [{ Build: built({ status: 'in_flight', why: 'pull request 3' }) }, 'in_flight'],
    [{ Review: null }, 'blocked'], [{ Review: boom }, 'blocked'], [{ Review: reviewed({ read: [] }) }, 'blocked'], [{ Review: reviewed({ verdict: 'fix_first' }) }, 'blocked'], [{ Finish: null }, 'blocked'], [{ Finish: boom }, 'blocked']]
  for (const [parts, status] of cases) {
    const { result, calls } = await ship([unit('A')], parts)
    assert.deepEqual([result.done.length, result.not_done[0].status, inPhase(calls, 'Push').length], [0, status, 0])
    assert.ok(result.not_done[0].why, 'a reason')
  }
})

test('ship pushes nothing with a red gate, and the word ready proves nothing', async () => {
  const why = async (over, parts = {}, u = {}) => {
    const { result, calls } = await ship([unit('A', u)], { Finish: finished(over), ...parts })
    return inPhase(calls, 'Push').length ? 'pushed' : result.not_done[0].why
  }
  assert.equal(await why({}), 'pushed')
  assert.match(await why({ gate: [...gate, { cmd: 'npm run lint', exit: 2, tail: 'no-undef' }] }), /gate is red: npm run lint \(exit 2\) no-undef/)
  assert.match(await why({ gate: [] }), /no gate was run/)
  assert.match(await why({ head: '' }), /names no commit/)
  assert.match(await why({}, {}, { gate: ['npm run e2e'] }), /left out: npm run e2e/)
  assert.match(await why({ status: 'blocked', why: 'three tries' }), /three tries/)
  const open = { Review: reviewed({ findings: [finding()], paths: [{ rule: 'r', place: 'p', covered: false, harm: 'h' }] }) }
  assert.equal(await why({}, open), 'pushed')
  assert.match(await why({ answers: [{ id: 'P1', answer: 'fixed', how: 't' }] }, open), /without an answer: P2 not covered: r at p/)
  assert.match(await why({ answers: [{ id: 'P1', answer: 'fixed', how: 't' }, { id: 'P2', answer: 'rejected', how: ' ' }] }, open), /without an answer: P2/)
  assert.match(await why({ answers: [] }, {}, { acceptance: ['it sorts'] }), /nobody showed that it holds: it sorts/)
})

test('ship: a risky change with repairs is read once more as a whole, and what that finds stops the push', async () => {
  const final = o => o.label.includes(':final')
  const go = async (last, u = { risky: true }, Finish = finished()) => {
    const { result, calls } = await ship([unit('A', u)], { Review: (p, o) => final(o) ? typeof last === 'function' ? last() : last : reviewed({ findings: [finding()] }), Finish })
    return { row: [...result.done, ...result.not_done][0], finals: calls.filter(final), pushes: inPhase(calls, 'Push').length }
  }
  const good = await go(reviewed({ live: ['run it'] }))
  assert.deepEqual([good.finals.length, good.pushes, good.row.status, good.row.live], [1, 1, 'pr_open', ['run it']])
  assert.match(good.finals[0].prompt, /at commit a1b2c3d4e5, not only the repairs/)
  const bad = await go(reviewed({ findings: [finding({ severity: 'critical', what: 'order of the migration' })] }))
  assert.deepEqual([bad.pushes, bad.row.status, bad.row.unanswered.length], [0, 'blocked', 1])
  assert.match(bad.row.why, /order of the migration/)
  for (const dead of DEAD) { const r = await go(dead); assert.deepEqual([r.pushes, r.finals.length], [0, 2]); assert.match(r.row.why, /last reading/) }
  assert.equal((await go(reviewed({ findings: [nit] }))).pushes, 1)
  assert.equal((await go(null, {})).pushes, 1, 'not risky: no last reading')
  const no = finished({ answers: ['P1', 'P2'].map(id => ({ id, answer: 'rejected', how: 'b.ts:9' })) })
  assert.deepEqual([(await go(null, { risky: true }, no)).finals.length], [0], 'nothing repaired: no last reading')
  const mixed = finished({ answers: [{ id: 'P1', answer: 'fixed', how: 't' }, { id: 'P2', answer: 'rejected', how: 'b.ts:9' }] })
  const again = await go(reviewed({ findings: [finding()] }), { risky: true }, mixed)
  assert.deepEqual([again.pushes, again.row.status], [0, 'blocked'], 'a rejected point that is raised again stops the push')
  const no2 = reviewed({ verdict: 'fix_first', acceptance: [{ n: 1, holds: 'no', proof: 'b.ts:9' }] })
  for (const acceptance of [['it sorts'], undefined]) assert.equal((await go(no2, { risky: true, acceptance }, finished({ files: ['z.ts'] }))).pushes, 0, 'an acceptance point that fails')
  const left = await ship([unit('A', { risky: true })], { Build: built({ off_brief: ['kept the route'] }), Review: reviewed({ findings: [nit] }), Finish: finished({ files: ['z.ts'] }) })
  assert.match(inPhase(left.calls, 'Finish')[0].prompt, /resolved a conflict belongs in files/)
  assert.deepEqual(left.calls.filter(final).map(c => /kept the route/.test(c.prompt)), [true], 'a repair nobody asked for is read too')
  assert.match(again.finals[0].prompt, /Raised before and rejected[\s\S]*b\.ts:9/)
})

test('ship: a push counts when the remote shows the commit of the gate, and a link', async () => {
  for (const [Push, why] of [[null, /pushing agent died/], [boom, /pushing agent died/], [pushed({ pushed: false, why: 'refused' }), /not pushed: refused/], [pushed({ head: 'ffffffffff' }), /the gate ran on a1b2c3d4e5, the remote shows ffffffffff/],
    [pushed({ head: '' }), /remote shows nothing/], [pushed({ pr_url: '' }), /no link/]]) {
    const { result } = await ship([unit('A')], { Push })
    assert.equal(result.done.length, 0)
    assert.match(result.not_done[0].why, why)
  }
  const local = await ship([unit('A', { stop: 'local' })])
  assert.deepEqual([local.result.done[0].status, inPhase(local.calls, 'Push').length], ['local_ready', 0])
})

test('ship: what was found survives, one failure stops nobody, shared rules are named', async () => {
  const dead = await ship([unit('A')], { Review: reviewed({ findings: [finding()], live: ['run it'] }), Finish: boom })
  assert.deepEqual([dead.result.not_done[0].found, dead.result.not_done[0].unanswered, dead.result.not_done[0].live], [1, ['P1 a.ts:1 w'], ['run it']])
  const three = await ship([unit('A'), unit('B'), unit('C')], { Build: (p, o) => o.label === 'build:A' ? boom() : built({ files: [o.label], off_brief: ['kept the route'] }), Review: reviewed({ touches: ['orders.status', 'constructor'] }) })
  assert.deepEqual([three.result.done.map(r => r.key), three.result.not_done.map(r => r.key)], [['B', 'C'], ['A']])
  assert.deepEqual(three.result.overlaps, ['orders.status: B, C', 'constructor: B, C'])
  assert.ok([...inPhase(three.calls, 'Review'), ...inPhase(three.calls, 'Finish')].every(c => /kept the route/.test(c.prompt)))
  const no = await ship([unit('A')], { Review: reviewed({ findings: [finding()] }), Finish: finished({ answers: [{ id: 'P1', answer: 'rejected', how: 'b.ts:9' }] }) })
  assert.deepEqual(no.result.done[0].rejected, [{ what: 'P1 a.ts:1 w', why: 'b.ts:9' }])
})

test('ship: each builder has a worktree of its own and knows whose files are taken', async () => {
  const { calls } = await ship([unit('A', { branch: 'feat/x', owns: ['a.ts'] }), unit('B', { branch: 'fix/x', owns: ['b.ts'], risky: true }), unit('C', { light: true, repo: '/work/shop-ui' })])
  const prompt = k => calls.find(c => c.label === 'build:' + k)
  assert.match(prompt('A').prompt, /worktree \/work\/shop-api\/\.claude\/worktrees\/feat-x[\s\S]*hands off: b\.ts \(B\)/)
  assert.match(prompt('B').prompt, /worktrees\/fix-x/)
  assert.doesNotMatch(prompt('C').prompt, /hands off/)
  assert.deepEqual([prompt('A').model, prompt('C').model], ['opus', 'sonnet'])
  assert.deepEqual(['A', 'B'].map(k => calls.filter(c => c.label.startsWith('review:' + k)).length), [1, 2])
  assert.ok(inPhase(calls, 'Review').every(c => c.agentType === 'overwatch:reviewer'))
})

// ---------------------------------------------------------------- green

const stateOf = async (parts, over = {}, more = {}) => { const { result, calls } = await green([entry('A', over)], parts, more); return { ...result.rows[0], result, calls, pushes: inPhase(calls, 'Push').length } }

test('green refuses a bad start', async () => {
  for (const prs of [[], series(7, entry), [entry('A', { pr: undefined })], [entry('A', { worktree: '' })], [entry('A'), entry('B', { worktree: '/wt/A' })]]) await refuses('green', { ask: 'x', prs }, /./)
})

test('green leaves alone what is not its business', async () => {
  const quiet = await stateOf({ Sort: sorted({ others: [before('https://github.com/x/1')] }) })
  assert.deepEqual([quiet.status, quiet.calls.length, quiet.result.red_for_everybody], ['nothing_to_do', 1, ['scan: https://github.com/x/1']])
  assert.equal((await stateOf({ Sort: sorted({ others: [{ ...caused, state: 'running' }] }) })).status, 'still_running')
  for (const over of [{ own: false }, { open: false }]) { const r = await stateOf({ Sort: sorted(over) }); assert.deepEqual([r.status, r.calls.length], ['blocked', 1]) }
})

test('green: no check read is not nothing red, and red before needs a link', async () => {
  for (const [Sort, why] of [[sorted({ passed: [], others: [] }), /no check was read/], [sorted({ others: [before('it was so yesterday')] }), /without a link/], [null, /died/], [boom, /died/]]) {
    const r = await stateOf({ Sort })
    assert.deepEqual([r.status, r.calls.length], ['blocked', 2])
    assert.match(r.why, why)
  }
  const second = await stateOf({ Sort: (p, o) => o.label.startsWith('sort-again') ? sorted() : sorted({ others: [before('')] }) })
  assert.equal(second.status, 'pushed')
  assert.equal((await stateOf({ Sort: sorted({ others: [before('')] }) }, {}, { known_red: ['scan'] })).status, 'nothing_to_do')
})

test('green pushes only after a repair with commits, a green gate and a second pair of eyes', async () => {
  const good = await stateOf({})
  assert.deepEqual([good.status, good.pushes, good.gate], ['pushed', 1, ['npm test: exit 0']])
  assert.match(good.why, /nobody has seen it green/)
  const ok = { ok: true, read: ['a.ts'], problems: [] }
  for (const [parts, why] of [[{ Repair: null }, /died/], [{ Repair: boom }, /died/], [{ Repair: repaired({ gate: [] }) }, /no gate/], [{ Repair: repaired({ gate: [{ cmd: 'npm test', exit: 1, tail: 'FAIL' }] }) }, /gate is red: npm test \(exit 1\) FAIL/],
    [{ Repair: repaired({ commits: [] }) }, /unit is red[\s\S]*names no commit/], [{ Repair: repaired({ status: 'nothing_to_do' }) }, /names no commit/], [{ Check: null }, /checking agent died/], [{ Check: boom }, /checking agent died/],
    [{ Check: { ...ok, ok: false } }, /said no/], [{ Check: { ...ok, problems: ['lost a commit'] } }, /lost a commit/], [{ Check: { ...ok, read: [] } }, /opened nothing/]]) {
    const r = await stateOf(parts)
    assert.deepEqual([r.status, r.pushes], ['blocked', 0])
    assert.match(r.why, why)
  }
  assert.match((await stateOf({ Push: pushed({ head: 'ffffffffff' }) })).why, /the remote shows/)
})

test('green goes on for a conflict, for the queue and for branches to join', async () => {
  for (const over of [{ conflict: true }, { must_update: true }, { left_queue: 'unit failed there' }]) assert.equal((await stateOf({ Sort: sorted({ others: [], ...over }) })).status, 'pushed')
  const queue = await stateOf({ Sort: sorted({ others: [], left_queue: 'it failed with #12' }), Repair: repaired({ status: 'nothing_to_do', commits: [], why: '#12 is out' }) })
  assert.deepEqual([queue.status, queue.why], ['nothing_to_do', '#12 is out'])
  const join = await stateOf({}, { pr: undefined, join: ['origin/a', 'origin/b'] })
  assert.deepEqual(join.calls.map(c => c.phase), ['Repair', 'Check', 'Push'])
  assert.match(join.calls[0].prompt, /origin\/a, origin\/b/)
})

// ---------------------------------------------------------------- prove

test('prove refuses production and a bad start', async () => {
  const at = (name, kind = 'test', how = 'ssh web-01') => ({ site: { name, kind, how } })
  for (const over of [at('shop', 'production'), { site: { name: 'shop', how: 'x' } }, at('production'), at('shop-prod'), at('Live'), at('shop', 'test', 'https://prod.example.com/api'), at('shop', 'test', 'ssh prod-01'), at('shop', 'test', ''),
    { expect: [] }, { expect: [{ service: 'api', repo: '/r', commit: 'main' }] }, { checks: [] }, { prefix: '' }, { checks: [{ key: 'P1', criterion: 'c' }, { key: 'P1', criterion: 'd' }] }]) await refuses('prove', site(over), /./)
  for (const over of [at('preprod'), at('non-production'), at('delivery'), at('product test'), at('shop', 'local', 'http://localhost:8080, see docs/live.md')]) assert.equal((await prove({}, over)).result.verdict, 'PROVEN')
})

test('prove stops when the site looks like production or does not run the commit', async () => {
  for (const [Deployed, verdict] of [[there([runs()], { production: 'yes' }), 'REFUSED'], [there([runs()], { production: 'unsure' }), 'REFUSED'], [there([runs('no')]), 'NOT_DEPLOYED'], [there([runs('unknown')]), 'NOT_PROVEN'], [there([]), 'NOT_PROVEN'],
    [there([runs(), runs('no')]), 'NOT_DEPLOYED'], [there([runs('yes', { running: '' })]), 'NOT_PROVEN'], [there([runs('yes', { commit: '' })]), 'NOT_PROVEN'], [null, 'NOT_PROVEN'], [boom, 'NOT_PROVEN']]) {
    const { result, calls } = await prove({ Deployed })
    assert.deepEqual([result.verdict, calls.length, result.results.map(r => r.result)], [verdict, 1, ['NOT_RUN', 'NOT_RUN']])
  }
  const two = await prove({ Deployed: there([runs('yes', { commit: 'aaaaaaaaaa' }), runs('no', { commit: 'bbbbbbb' })]) }, { expect: ['aaaaaaa', 'bbbbbbb'].map(commit => ({ service: 'api', repo: '/r', commit })) })
  assert.deepEqual(two.result.deployed.map(d => d.contains), ['yes', 'no'])
})

test('prove: a pass needs a quote and a second agent that saw it too', async () => {
  const good = await prove()
  assert.deepEqual([good.result.verdict, good.result.why], ['PROVEN', '2 of 2 points proven'])
  const first = (verdict, why = 'w') => p => ({ verdicts: asked(p).map(key => ({ key, verdict: key === 'P1' ? verdict : 'confirmed', why })) })
  for (const Doubt of [first('unsupported'), first('refuted'), p => ({ verdicts: allSure(p).verdicts.filter(v => v.key !== 'P1') }), p => ({ verdicts: [...allSure(p).verdicts, ...first('refuted')(p).verdicts] })]) {
    const { result } = await prove({ Doubt })
    assert.deepEqual([result.verdict, result.results.map(r => r.result)], ['PARTLY_PROVEN', ['NOT_CONFIRMED', 'PASS']])
  }
  for (const parts of [{ Doubt: null }, { Doubt: boom }, { Doubt: first('confirmed', '') }, { Test: p => ({ ...allPass(p), results: asked(p).map(k => tested(k, 'pass', { saw: ' ' })) }) }]) assert.equal((await prove(parts)).result.verdict, 'NOT_PROVEN')
})

test('prove: a tester that dies leaves NOT_RUN for its points and a hint where to clean up', async () => {
  for (const Test of [...DEAD, { results: [], defects: [], leftovers: ['proof-1'] }]) {
    const { result } = await prove({ Test })
    assert.deepEqual([result.verdict, result.results.map(r => r.result)], ['NOT_PROVEN', ['NOT_RUN', 'NOT_RUN']])
    assert.match(result.leftovers.join(), /proof-/)
  }
  const stuck = await prove({ Test: p => ({ ...allPass(p), results: asked(p).map(k => tested(k, k === 'P1' ? 'blocked' : 'not_testable')) }) })
  assert.deepEqual([stuck.result.results.map(r => r.result), inPhase(stuck.calls, 'Doubt').length], [['BLOCKED', 'NOT_TESTABLE'], 0])
})

test('prove: bad news wins, and a failure under a stray key is kept as a defect', async () => {
  const { result } = await prove({ Test: { results: [tested('P1'), tested('P1', 'fail'), tested('other', 'fail')], defects: [], leftovers: [] } }, { checks: [{ key: 'P1', criterion: 'c' }] })
  assert.deepEqual([result.verdict, result.results[0].result, result.defects.map(d => d.title)], ['FAILED', 'FAIL', ['other failed']])
})

test('prove: nine tracks share four testers without dropping a point', async () => {
  const checks = series(9, key => ({ key, track: 'of ' + key, criterion: 'c' }))
  const { result, calls } = await prove({}, { checks })
  assert.deepEqual([inPhase(calls, 'Test').length, result.verdict, result.results.length], [4, 'PROVEN', 9])
})

// ---------------------------------------------------------------- the fence of the browser

test('the read-only fence stops writes, lets reads and one named path through', async () => {
  const fence = new Function('return ' + read('browser/read-only-fence.js').replace(/^\/\/.*\n/gm, '').trim())()
  const session = lets => { const c = { fenceLets: lets, route: async (_, h) => { c.handler = h } }; return { c, page: { context: () => c } } }
  const send = (c, method, url) => { let did; c.handler({ request: () => ({ method: () => method, url: () => url }), fallback: () => { did = 'passed' }, abort: () => { did = 'stopped' } }); return did }
  const { c, page } = session('^/session/refresh$')
  await fence(page)
  assert.deepEqual([send(c, 'GET', 'https://shop.example.com/api?x=1'), send(c, 'DELETE', 'https://shop.example.com/api/orders/3?force=1'), send(c, 'POST', 'https://shop.example.com/session/refresh'), send(c, 'POST', 'https://shop.example.com')], ['passed', 'stopped', 'passed', 'stopped'])
  assert.deepEqual(c.fence.stopped, ['DELETE /api/orders/3', 'POST /'])
  assert.match(await fence(page), /up already, stopped so far: 2/)
  const bad = session('(')
  await assert.rejects(fence(bad.page))
  assert.equal(bad.c.fence, undefined)
})
