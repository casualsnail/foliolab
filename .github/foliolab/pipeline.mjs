// Shared feed validation is run in both the read-only research and write jobs.
import assert from 'node:assert/strict'
import { appendFileSync, mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { history, merge, readJSON, apply, validate, canonical } from './scripts/daily.mjs'
import { sources } from './src/articles.js'

const [op, work, day, mode] = process.argv.slice(2)
const realDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date())
assert.equal(day, realDay, 'Only the current Shanghai day may be published')
const feed = history('.')
const all = [...feed.items, ...feed.older, ...feed.supplements]
const today = feed.items.filter((x) => x.added === day)
const root = fileURLToPath(new URL('.', import.meta.url))
assert(feed.items.length && feed.items[0].added <= day)
assert([0, 10].includes(today.length))
const hosts = new Set(readJSON(join(root, 'hosts.json')))
if (op === 'plan') {
  mkdirSync(work, { recursive: true })
  writeFileSync(join(work, 'history.json'), JSON.stringify([...all, ...Object.values(sources)]))
  const ready = today.length === 0 || mode === 'preview'
  if (process.env.GITHUB_OUTPUT) appendFileSync(process.env.GITHUB_OUTPUT, 'needed=' + ready + '\n')
  console.log(day, 'prior feed size', all.length, 'today', today.length, 'collect:', ready)
} else {
  assert(['check', 'publish'].includes(op))
  const batch = readJSON(join(work, 'batch.json'))
  assert(Array.isArray(batch) && batch.length === 10)
  const seen = new Set(all.flatMap((x) => [x.url, x.alternate].filter(Boolean)).map(canonical))
  for (const [idx, item] of batch.entries()) {
    assert.equal(item.added, day)
    assert.equal(item.id, 'd-' + day.replaceAll('-', '') + '-' + String(idx + 1).padStart(2, '0'))
    for (const url of [item.url, item.alternate].filter(Boolean)) {
      assert(hosts.has(new URL(url).hostname))
      assert(!seen.has(canonical(url)), 'Already published')
    }
    for (const key of ['title', 'summary', 'action', 'source']) {
      assert(!/[\u0000-\u001f<>]|https?:|www\.|@/i.test(item[key]))
    }
    assert(
      !all.some((x) => x.summary === item.summary || x.title === item.title || x.action === item.action),
    )
  }
  validate(batch)
  if (!today.length) assert(merge(feed, day, batch))
  else assert(mode === 'preview' && op === 'check')
  if (op === 'publish') {
    assert(mode === 'live' && !today.length && process.env.GITHUB_REPOSITORY === 'casualsnail/foliolab')
    assert.equal(process.env.GITHUB_REF, 'refs/heads/main')
    const changed = apply('.', day, batch)
    assert(
      changed.length >= 1 && changed.every((x) => /^(daily\.json|archive\/\d{4}-\d{2}\.json)$/.test(x)),
    )
    const after = history('.')
    assert.deepEqual(after.supplements, feed.supplements)
    assert.deepEqual([...after.items, ...after.older], [...batch, ...feed.items, ...feed.older])
    console.log('Validated append:', changed)
  }
  const stats = Object.fromEntries(
    ['作品集', '设计方法', '面试经验'].map((k) => [k, batch.filter((x) => x.category === k).length]),
  )
  console.log('Validated 10 new items', stats)
  if (process.env.GITHUB_STEP_SUMMARY)
    appendFileSync(
      process.env.GITHUB_STEP_SUMMARY,
      '### FolioLab ' +
        day +
        ' · ' +
        mode +
        ' · ' +
        op +
        '\n\n' +
        Object.entries(stats)
          .map(([k, v]) => k + ' ' + v)
          .join(' / ') +
        '\n',
    )
}
