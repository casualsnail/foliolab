// Run in the project directory, e.g. node scripts/daily.mjs --add 2026-12-14 .tmp/new.json
import assert from 'node:assert/strict'
import { existsSync, readFileSync, mkdirSync, renameSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { sources } from '../src/articles.js'
import { channelOf, hostOf, mediaKey } from '../src/channels.js'

export const readJSON = (path) => JSON.parse(readFileSync(path, 'utf8'))
const iso = (value) =>
  typeof value === 'string' &&
  /^\d{4}-\d{2}-\d{2}$/.test(value) &&
  Number.isFinite(Date.parse(value)) &&
  new Date(value).toISOString().slice(0, 10) === value
const polish = (str) =>
  str
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[\p{P}\p{S}\s]/gu, '')
const shaKeys = [
  'id',
  'added',
  'published',
  'title',
  'summary',
  'action',
  'source',
  'url',
  'role',
  'category',
].sort()
const isMonth = (x) => /^\d{4}-(0[1-9]|1[0-2])$/.test(x)
export function canonical(raw) {
  const url = new URL(raw)
  assert.equal(url.protocol, 'https:')
  assert(
    !url.username &&
      !url.password &&
      !url.port &&
      !url.hostname.includes(':') &&
      !/^\d+\./.test(url.hostname),
  )
  assert(
    url.hostname.includes('.') && !/\.(?:local|internal|localhost|test|invalid)$/i.test(url.hostname),
    '只收录公开网页',
  )
  assert(
    !/(?:^|[?&])(?:auth|token|key|access_token|signature|xsec_token|auth_token|code|session|email|password)=/i.test(
      url.search,
    ),
    '链接含敏感参数',
  )
  const media = mediaKey(raw)
  if (media) return media
  const drop =
    /^(utm_.+|spm|from|ref|sourceSSR|share(_.*)?|fbclid|gclid|tracking|referrer|source|igsh|si)$/i
  for (const key of [...url.searchParams.keys()]) if (drop.test(key)) url.searchParams.delete(key)
  url.searchParams.sort()
  return (
    hostOf(raw) +
    decodeURI(url.pathname)
      .replace(/\/+$/, '')
      .replace(/\/index\.html?$/, '') +
    url.search
  )
}

export function validate(entries, supplements = []) {
  assert(Array.isArray(entries) && Array.isArray(supplements))
  const urls = new Set(Object.values(sources).map((s) => canonical(s.url)))
  const titles = new Set(Object.values(sources).map((s) => polish(s.title)))
  const summaries = new Set(),
    actions = new Set(),
    counts = new Map(),
    ids = new Set()
  const unique = (set, key, kind) => {
    assert(!set.has(key), '重复' + kind + ' ' + key)
    set.add(key)
  }
  for (const [index, entry] of [...entries, ...supplements].entries()) {
    const extra = index >= entries.length
    const { alternate, channel, ...required } = entry
    assert.deepEqual(Object.keys(required).sort(), shaKeys)
    assert(
      channel === undefined || (channel === 'podcast' && channelOf(entry) === 'podcast'),
      '无效播客标记',
    )
    const { id, added, published, role, category, url, title, source, summary, action } = entry
    assert(
      iso(added) && (published === null || (iso(published) && published <= added)),
      '日期无效 ' + id,
    )
    if (extra) assert(id === 'd-extra-' + channelOf(entry) && channelOf(entry) !== 'web', '加更编号无效')
    else
      assert(
        id.startsWith('d-' + added.replaceAll('-', '') + '-') && /^d-\d{8}-(0[1-9]|10)$/.test(id),
        'ID 错误 ' + id,
      )
    assert(
      ['ux', 'creative', 'brand', 'all'].includes(role) &&
        ['作品集', '面试经验', '设计方法'].includes(category),
    )
    for (const [str, min, max] of [
      [source, 2, 60],
      [title, 10, 50],
      [summary, 50, 170],
      [action, 16, 110],
      [url, 12, 480],
      ...(alternate === undefined ? [] : [[alternate, 12, 480]]),
    ]) {
      assert(
        typeof str === 'string' && str.trim() === str && str.length >= min && str.length <= max,
        '长度或格式不符 ' + str,
      )
      assert(!/[<>\u0000-\u001f\u202a-\u202e\u2066-\u2069]/u.test(str), '内容含标记或控制字符')
    }
    assert(!/https?:|www\./i.test(source + title + summary + action), '正文不要嵌入网址')
    unique(ids, id, '编号')
    unique(urls, canonical(url), '链接')
    if (alternate !== undefined) unique(urls, canonical(alternate), '链接')
    unique(titles, polish(title), '标题')
    unique(summaries, polish(summary), '摘要')
    unique(actions, polish(action), '练习')
    // The three launch supplements share all deduplication rules, outside the daily quota.
    if (extra) continue
    const totals = counts.get(added) || new Map()
    const host = channelOf(entry) === 'youtube' ? 'youtube.com' : hostOf(url)
    totals.set(host, (totals.get(host) || 0) + 1)
    counts.set(added, totals)
    assert(totals.get(host) <= 3, '同一站点每日最多三条')
  }
  for (const [day, map] of counts) {
    assert.equal(
      [...map.values()].reduce((x, y) => x + y, 0),
      10,
      day + ' 每批应有十条',
    )
    assert(map.size >= 5, '每天至少覆盖五个来源域名')
  }
  return entries
}

export function history(base = 'public') {
  const feed = readJSON(join(base, 'daily.json'))
  assert(Array.isArray(feed.items) && Array.isArray(feed.archives))
  assert(feed.archives.every(isMonth))
  const older = feed.archives.flatMap((m) => {
    const rows = readJSON(join(base, 'archive', m + '.json'))
    assert(rows.every((x) => x.added.startsWith(m + '-')))
    return rows
  })
  const { supplements = [] } = feed
  validate([...feed.items, ...older], supplements)
  return { ...feed, older, supplements }
}

export function merge(feed, day, batch) {
  const { items, archives, older, supplements = [] } = feed
  assert(iso(day))
  const existing = items.concat(older).filter((x) => x.added === day)
  if (existing.length) {
    assert.deepEqual(existing, batch, '当日已入库，禁止覆盖')
    return null
  }
  assert(
    items.every((i) => i.added < day),
    '只能追加晚于最新记录的批次',
  )
  assert.equal(batch.length, 10)
  assert(batch.every((e, i) => e.added === day && e.id.endsWith('-' + String(i + 1).padStart(2, '0'))))
  validate([...batch, ...items, ...older], supplements)
  const previous = items[0]?.added.slice(0, 7)
  if (!previous || previous === day.slice(0, 7))
    return { feed: { archives, supplements, items: [...batch, ...items] } }
  return {
    month: previous,
    archived: items,
    feed: { archives: [previous, ...archives], supplements, items: batch },
  }
}
function atomic(path, data) {
  writeFileSync(path + '.new', JSON.stringify(data, null, 2) + '\n')
  renameSync(path + '.new', path)
}
export function apply(base, day, batch) {
  const change = merge(history(base), day, batch)
  if (!change) return []
  const files = []
  if (change.month) {
    const name = 'archive/' + change.month + '.json'
    mkdirSync(join(base, 'archive'), { recursive: true })
    const path = join(base, name)
    if (existsSync(path)) assert.deepEqual(readJSON(path), change.archived)
    else atomic(path, change.archived)
    files.push(name)
  }
  atomic(join(base, 'daily.json'), change.feed)
  files.push('daily.json')
  return files
}
if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const [op, day, path] = process.argv.slice(2)
  if (op === '--add') {
    const files = apply('public', day, readJSON(path))
    console.log('更新清单', files)
  } else assert(!op || op === '--check', '请使用 --check 或 --add 日期 文件')
  const { items, older, archives, supplements } = history()
  console.log(
    '收录日期',
    items[0]?.added,
    '日更',
    items.length + older.length,
    '加更',
    supplements.length,
    '已归档月份',
    archives,
  )
}
