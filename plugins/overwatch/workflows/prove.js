export const meta = {
  name: 'prove',
  description: 'Asks a test environment which commits it runs, tries every point on it, and lets a second agent doubt each result. Refuses production',
  whenToUse: 'Something was deployed to a test environment and somebody is about to call the ticket done.',
  phases: [{ title: 'Deployed' }, { title: 'Test' }, { title: 'Doubt' }],
}

// args, an object:
//   ask, dir           the words of the owner; folder for the evidence, absolute
//   site: { name, kind, how, limits? }   kind is test, dev, staging, preview or local; how to reach it, in words: address, the file with the key, where a service says its commit; what is off limits
//   expect: [{ service, repo, commit }]  what has to run there, repo as an absolute path
//   checks: [{ key, criterion, how?, track? }]   1 to 40; points of one track run one after another, tracks side by side
//   prefix             marks what this run creates, and only marked things may be changed or removed
//   may_create?: []    the only kinds it may create; default whatever a point needs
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

const A = given
for (const k of ['ask', 'dir', 'prefix']) if (!filled(A[k])) refuse('prove needs {ask, dir, site, expect, checks, prefix}, not words, and ' + k + ' is missing: the skill overwatch:work shows how')
const site = A.site || {}, expect = A.expect || [], checks = A.checks || []
if (!filled(site.name) || !filled(site.how)) refuse('site needs a name and how to reach it')
if (!['test', 'dev', 'staging', 'preview', 'local'].includes(site.kind)) refuse('site.kind has to be test, dev, staging, preview or local: prove never runs on production')
// the name and every host are read too, whatever kind says
const hosts = [...site.how.matchAll(/(?:\/\/|@|\bssh\s+)([\w.-]+)/gi)].map(m => m[1])
const live = [site.name, ...hosts].find(s => /(^|[^a-z])(prod|production|prd|live)(?![a-z])/i.test(s.replace(/(non|not|pre)[-_ ]?prod(uction)?/gi, '')))
if (live) refuse('"' + live + '" reads like production, and prove never runs there')
if (!expect.length || expect.some(e => !filled(e.service) || !filled(e.repo) || !/^[0-9a-f]{7,40}$/i.test(e.commit || ''))) refuse('expect needs service, repo and commit for each service, the commit with 7 to 40 characters')
if (!checks.length || checks.length > 40 || checks.some(c => !filled(c.key) || !filled(c.criterion))) refuse('prove takes 1 to 40 checks, each with key and criterion')
if (new Set(checks.map(c => c.key)).size < checks.length) refuse('two checks have the same key')

const HEAD = quoted(A) + 'Site: ' + site.name + ', a ' + site.kind + ' environment. How to reach it: ' + site.how + (site.limits ? '\nOff limits: ' + site.limits : '')
  + '\nNever print a key: load it from its file into a variable. Evidence goes into ' + A.dir + '.\n'
// when agents disagree, believe the bad news
const worst = (order, list, word) => order.flatMap(w => list.filter(x => x[word] === w))[0]

const d = await start('deployed', 'Deployed', 'sonnet', shape({
  production: { ...oneOf('no', 'yes', 'unsure'), description: 'does this site itself look like the one customers use' }, production_why: string,
  rows: many({ service: string, commit: { ...string, description: 'the expected commit, as given' }, running: string, contains: oneOf('yes', 'no', 'unknown'), how_read: string }),
}), HEAD + 'Change nothing. First say from the site itself whether it is production. Then say which commit each service runs, read from the running service: its version route, or the image of the running container. A workflow, a tag or a manifest only says what somebody wanted.\n'
  + 'contains is yes when git merge-base --is-ancestor <expected> <running> holds in the given repository after a fetch. Behind a load balancer ask several times: replicas that disagree make it no. If you got no reading (denied, timed out, unreachable) the answer is unknown, because no is a claim too. Every expected commit has its row.\nExpected: ' + JSON.stringify(expect))
const deployed = expect.map(e => {
  const rows = (d ? d.rows : []).filter(r => r.service === e.service && r.commit && (r.commit.startsWith(e.commit) || e.commit.startsWith(r.commit)))
  const r = worst(['no', 'unknown', 'yes'], rows.map(x => x.contains === 'yes' && !(filled(x.running) && filled(x.how_read)) ? { ...x, contains: 'unknown' } : x), 'contains')
  const { running, contains, how_read } = r || { running: '', contains: 'unknown', how_read: 'nobody reported it' }
  return { service: e.service, commit: e.commit, running, contains, how_read }
})
const stop = (verdict, why) => { log(verdict + ': ' + why); return { verdict, why, deployed, results: checks.map(({ key, criterion }) => ({ key, criterion, saw: '', result: 'NOT_RUN', why })), defects: [], leftovers: [] } }
if (d && d.production !== 'no') return stop('REFUSED', 'the site may be production: ' + d.production_why)
const absent = deployed.filter(r => r.contains !== 'yes')
if (absent.length) return stop(absent.find(r => r.contains === 'no') ? 'NOT_DEPLOYED' : 'NOT_PROVEN', absent.map(r => r.service + ' runs ' + (r.running || 'an unknown commit') + ', expected ' + r.commit).join('; '))
log(deployed.length + ' of ' + expect.length + ' expected commits run there')

// four tracks at most, and none is dropped
const names = [...new Set(checks.map(c => c.track || 'main'))]
const lanes = names.slice(0, 4).map((name, i) => ({ name, checks: checks.filter(c => names.indexOf(c.track || 'main') % 4 === i) }))
const TESTED = shape({
  results: many({ key: string, result: oneOf('pass', 'fail', 'blocked', 'not_testable'), did: string, saw: { ...string, description: 'the exact answer or log line' }, at_utc: string, evidence_file: string }),
  defects: many({ title: string, where: string, evidence: string }), leftovers: strings,
})
const test = lane => start('test:' + lane.name, 'Test', 'opus', TESTED, HEAD + 'Test these points, one after another:\n'
  + '1. Record how things are now.\n2. Act as a user or a client of the product does.\n3. Ask the system afterwards, with a separate read. The reply to your own write only shows what was promised.\n4. Then go one step aside: something that should be refused, nothing at all, another entrance. Trouble there is a defect, not a second result.\n'
  + 'One result per point, under the key it was given. An empty output is not a pass. blocked: you could not reach it, say why. not_testable: no live run can show it.\n'
  + 'You may wait for one thing, a condition on this site, with a time limit that you name.\n'
  + 'Names of what you create start with "' + A.prefix + '", and everything without that mark is off limits for changes.' + ((A.may_create || []).length ? ' You may create only: ' + A.may_create.join(', ') + '.' : '') + ' Remove your things at the end, leftovers lists the rest.\n'
  + 'Commands and answers of each point go into a file of their own in ' + A.dir + ', without keys.\nPoints: ' + JSON.stringify(lane.checks.map(({ key, criterion, how }) => ({ key, criterion, how }))))
const doubt = async (tested, lane) => {
  if (!tested) return { lane: lane.name, tested, verdicts: [] }
  const judged = tested.results.filter(r => r.result === 'pass' || r.result === 'fail')
  const v = judged.length ? await start('doubt:' + lane.name, 'Doubt', 'opus', shape({ verdicts: many({ key: string, verdict: oneOf('confirmed', 'unsupported', 'refuted'), why: { ...string, description: 'what you saw yourself' } }) }), HEAD
    + 'You did not run these tests, and you do not believe them yet. Without changing anything, read the evidence files and look at the site yourself.\n'
    + 'unsupported: the proof would look the same if the point were false. Think of blank output, a search too narrow to show the failure, the exit code of the wrong command in a pipe, "no errors" with no word on how many lines of which period, a claim that quotes nothing. refuted: you see the opposite on the site, or the failure was made by the test.\n'
    + 'Objects marked "' + A.prefix + '" were cleaned up after the test, so their absence is normal: use the evidence file, logs and records instead.' + (tested.leftovers.length ? ' Still there: ' + tested.leftovers.join('; ') + '.' : '') + '\n'
    + 'Points: ' + JSON.stringify(lane.checks.map(c => ({ key: c.key, criterion: c.criterion }))) + '\nResults: ' + JSON.stringify(judged), { effort: 'high' }) : null
  return { lane: lane.name, tested, verdicts: v ? v.verdicts : [] }
}
const parts = (await pipeline(lanes, test, doubt)).map((p, i) => p || { lane: lanes[i].name, tested: null, verdicts: [] })

const results = checks.map(c => {
  const at = parts[lanes.findIndex(l => l.checks.some(x => x.key === c.key))], row = (result, why, { saw, at_utc, evidence_file } = { saw: '', at_utc: '', evidence_file: '' }) => ({ key: c.key, result, why, criterion: c.criterion, saw, at_utc, evidence_file })
  const r = at.tested && worst(['fail', 'blocked', 'not_testable', 'pass'], at.tested.results.filter(x => x.key === c.key), 'result')
  if (!r) return row('NOT_RUN', at.tested ? 'no result came back' : 'the testing agent died')
  if (r.result === 'blocked' || r.result === 'not_testable') return row(r.result.toUpperCase(), r.did, r)
  const v = worst(['refuted', 'unsupported', 'confirmed'], at.verdicts.filter(x => x.key === c.key), 'verdict')
  if (r.result === 'fail') return row(v && v.verdict === 'refuted' ? 'NOT_CONFIRMED' : 'FAIL', v ? v.verdict + ': ' + v.why : 'nobody doubted it', r)
  // two agents and a quote make a pass, less does not
  if (!filled(r.saw)) return row('NOT_CONFIRMED', 'the pass quotes nothing', r)
  return v && v.verdict === 'confirmed' && filled(v.why) ? row('PASS', v.why, r) : row('NOT_CONFIRMED', v ? v.verdict + ': ' + (v.why || 'without a reason') : 'nobody doubted it: run the point again', r)
})
const n = word => results.filter(r => r.result === word).length, known = new Set(checks.map(c => c.key))
// a tester may report a failure under a key of its own: keep it as a defect
const strays = t => t.results.filter(r => r.result === 'fail' && !known.has(r.key)).map(({ key, did, saw }) => ({ title: key + ' failed', where: did, evidence: saw }))
const defects = parts.flatMap(p => p.tested ? p.tested.defects.concat(strays(p.tested)) : [])
const leftovers = parts.flatMap(p => p.tested ? p.tested.leftovers : ['the tester of ' + p.lane + ' died: look for things named ' + A.prefix + '...'])
const verdict = n('PASS') === results.length ? 'PROVEN' : n('FAIL') ? 'FAILED' : n('PASS') ? 'PARTLY_PROVEN' : 'NOT_PROVEN'
const why = n('PASS') + ' of ' + results.length + ' points proven'
log(verdict + ': ' + why + ', ' + defects.length + ' other defects seen')
return { verdict, why, deployed, results, defects, leftovers }
