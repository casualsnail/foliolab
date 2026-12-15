// Infer the format from public permalinks. Independent podcast sites may opt in explicitly.
export const hostOf = (url) => new URL(url).hostname.replace(/^(www\.|m\.)/, '')

export function channelOf({ url, channel }) {
  const host = hostOf(url)
  if (host === 'mp.weixin.qq.com') return 'wechat'
  if (['youtube.com', 'youtu.be', 'music.youtube.com'].includes(host)) return 'youtube'
  if (['xiaoyuzhoufm.com', 'podcasts.apple.com', 'open.spotify.com'].includes(host)) return 'podcast'
  return channel === 'podcast' ? 'podcast' : 'web'
}

// Return a stable content ID, null for an ordinary page, or reject a non-episode/channel link.
export function mediaKey(raw) {
  const { pathname, searchParams: params } = new URL(raw)
  const host = hostOf(raw)
  const type = channelOf({ url: raw })
  if (type === 'web') return null
  if (type === 'youtube') {
    const id =
      host === 'youtu.be'
        ? pathname.slice(1).replace(/\/$/, '')
        : pathname === '/watch'
          ? params.get('v')
          : /^\/(?:shorts|embed|live)\/([\w-]+)\/?$/.exec(pathname)?.[1]
    if (id && /^[\w-]{11}$/.test(id)) return 'youtube.com/watch?v=' + id
  }
  if (type === 'wechat') {
    const slug = /^\/s\/([\w-]+)\/?$/.exec(pathname)?.[1]
    if (slug) return host + '/s/' + slug
    const account = params.get('__biz'),
      mid = params.get('mid'),
      idx = params.get('idx')
    if (pathname === '/s' && account && mid && idx && /^\d+$/.test(mid) && /^\d+$/.test(idx))
      return host + '/s?' + new URLSearchParams({ __biz: account, mid, idx })
  }
  if (type === 'podcast') {
    if (host === 'podcasts.apple.com') {
      const episode = params.get('i')
      if (episode && /^\d+$/.test(episode)) return host + '/episode/' + episode
    } else {
      const episode = /^\/(?:intl-[\w-]+\/)?episode\/([\w-]+)\/?$/.exec(pathname)?.[1]
      if (episode) return host + '/episode/' + episode
    }
  }
  throw new Error('需要直达文章、视频或播客单集的链接')
}
